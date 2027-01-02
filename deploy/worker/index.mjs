import {riskPrompt} from "./risks.mjs";
import {primerPrompt} from "./primer.mjs";
import {industryAnswer,industryEvidence,industryPrompt} from "./industry.mjs";
import {industryInput,validateIndustry} from "../../frontend/src/pages-industry.ts";
import {primerInput,validatePrimer} from "../../frontend/src/pages-primer.ts";
import {riskBatches,validateRiskNotes} from "../../frontend/src/pages-insights.ts";
import {detailPrompt,detailsFrom} from "./details.mjs";
import { shareCandidates } from "../../frontend/src/pages-mix.ts";
import { comparison, contrast, screenFacts, screenText } from "../../frontend/src/pages-screen.ts";
import { compactPrompt, compactRows, editProfile, editedMix, editedRows, parse, prompt, contentOf, restoreAmounts, reviewContent, reviewPrompt, translationPrompt } from "./generation.mjs";
import { refreshFilings, parserVersion } from "./filings.mjs";
import { selectEvidence, fingerprint, withFilings } from "../../frontend/src/pages-evidence.ts";
import { reviewInput, translationBatches, validateReview, validateTranslations } from "../../frontend/src/pages-review.ts";
import { known } from "../../frontend/src/pages-translations.ts";
import { historyRoute, historicalCloses } from "./history.mjs";

const site = "https://yara-p.github.io";
// Peers and background reading move slowly. Read them again once a month.
const industryLife=30*86400000;
const model = "@cf/google/gemma-4-26b-a4b-it";
const filingRoute=/^\/v3\/(\d{10})\/filings$/;
const route = /^\/v1\/(\d{10})\/(en|zh)\/([a-f0-9]{64})$/;
const reportRoute = /^\/v2\/(\d{10})\/(en|zh)\/([a-f0-9]{64})\/(screen-[pfx]{18}|review|details|primer-business|primer-outlook|industry|risks-\d{1,2}|lines-\d{1,3})$/;
function matchPath(path){
  const match=filingRoute.exec(path)??route.exec(path)??reportRoute.exec(path);
  return match?.[2]==="en" && match[4]?.startsWith("lines-")?null:match;
}
const versions = {en:20,zh:20};

// Re-check filing-only reviews on cache hits as well as new generations.
function checkedReview(value,lang,profileOnly){
  if(profileOnly&&lang==="en"&&typeof value?.overall==="string"){
    const overall=value.overall.split(/(?<=[.!?])\s+/).filter(sentence=>
      !/insurance revenue.{0,55}(?:based on|driven by|depends on|determined by).{0,60}\bclaims\b/i.test(sentence)).join(" ");
    value={...value,overall};
  }
  return validateReview(value,lang,profileOnly);
}

function reply(status, data = {}) {
  return Response.json(data, {status, headers:{
    "Access-Control-Allow-Origin":site,
    "Cache-Control":status===200 ? data.partial?"no-store":"private, max-age=3600" : "no-store",
    "X-Content-Type-Options":"nosniff"
  }});
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const match = matchPath(url.pathname);
    const history=historyRoute.exec(url.pathname);
    if(request.method!=="GET" || !(match||history) || url.search || request.headers.get("Origin")!==site)return reply(403);
    try {
      const key = request.headers.get("CF-Connecting-IP");
      if(!key || !(await env.REQUESTS.limit({key})).success)return reply(429);
      if(history){
        const cache=globalThis.caches?.default;
        const saved=await cache?.match(request.url).catch(()=>undefined);
        if(saved)return saved;
        const result=await historicalCloses(history);
        if(result?.rows.length===history[2].split(",").length){
          const response=reply(200,result);
          response.headers.set("Cache-Control","public, max-age=3600, s-maxage=21600");
          if(cache)await cache.put(request.url,response.clone()).catch(()=>{});
          return response;
        }
        if(!result)return reply(400);
        return result.rows.length?reply(200,{...result,partial:true}):reply(503,result);
      }
      const id = env.PROFILES.idFromName(match[1]);
      return await env.PROFILES.get(id).fetch(request);
    } catch { return reply(503); }
  }
};

// One SQLite-backed object per CIK. Keep only the latest version per language.
// A visitor cannot supply any text, model, source URL or generation settings.
export class ProfileCache {
  constructor(ctx, env) {
    this.storage = ctx.storage;
    this.env = env;
    this.pending = new Map();
  }

  async fetch(request) {
    const [,cik,lang,hash,task="profile"] = matchPath(new URL(request.url).pathname);
    if(!lang){
      if(!this.pending.has("filings"))this.pending.set("filings",this.latest(cik).finally(()=>this.pending.delete("filings")));
      return reply(200,await this.pending.get("filings"));
    }
    const key = task+":"+lang+":"+hash;
    if(!this.pending.has(key)){
      const work = this.resolve(cik,lang,hash,request.headers.get("CF-Connecting-IP"),task)
        .catch(()=>({status:503})).finally(()=>this.pending.delete(key));
      this.pending.set(key,work);
    }
    const {status, data} = await this.pending.get(key);
    return reply(status,data);
  }

  async latest(cik){
    const saved=await this.storage.get("filings-v3");
    const base=await this.loadReport(cik).catch(()=>undefined)??{filings:[]};
    const unchanged=base.filings.filter(d=>["10-K","10-Q"].includes(d.form)).every(d=>
      saved?.filings.some(f=>f.filing_date>=d.filing_date));
    if(saved?.parser===parserVersion && saved.annualEnds && Object.hasOwn(saved,'cash') && unchanged && Date.now()-saved.at<(saved.checked&&!saved.incomplete?300000:30000))return saved;
    const fresh=await refreshFilings(this.env,cik,base,saved);
    fresh.cash??=null;
    await this.storage.put("filings-v3",fresh);
    return fresh;
  }

  async loadReport(cik) {
    const url = site+"/FirmScope/reports/"+cik+".bin";
    const raw = await fetch(url,{redirect:"manual",signal:AbortSignal.timeout(10000)});
    if(!raw.ok || !raw.body)return;
    return new Response(raw.body.pipeThrough(new DecompressionStream("gzip"))).json();
  }

  async loadDirectory() {
    const res=await fetch(site+"/FirmScope/directory.json",{redirect:"manual",signal:AbortSignal.timeout(15000)});
    if(res.ok)return res.json();
  }

  async resolve(cik, lang, hash, key,task) {
    const screening=task.startsWith("screen-");
    const facts=screening?screenFacts(task.slice(7),lang):undefined;
    if(screening && (!facts || await fingerprint(facts)!==hash))return {status:409};
    const primer=task.startsWith("primer-")?task.slice(7):undefined;
    const version = screening?5:primer?2:task==="industry"?1:task.startsWith("risks-")?4:task==="details"?8:task==="profile"?versions[lang]:task==="review"?15:2;
    const slot=screening?"screen:"+lang:task==="profile"?lang:task+":"+lang;
    const retry="retry:"+version+slot;
    const saved = await this.storage.get(slot);
    const cached=saved?.version===version && saved.hash===hash && (task!=="industry"||Date.now()-saved.at<industryLife);
    if(cached&&!saved.partial&&(!task.startsWith("risks-")||saved.riskCount===Object.keys(saved.risks??{}).length&&saved.riskRules===2)){
      if(task!=="review"||saved.review?.financial!=="")return {status:200,data:saved};
      const review=checkedReview(saved.review,lang,true);
      if(review)return {status:200,data:{...saved,review}};
    }
    const blocked=await this.storage.get(retry);
    if(blocked?.hash===hash && blocked.until>Date.now())return cached?{status:200,data:saved}:{status:429};
    const base=screening?{filings:[]}:await this.loadReport(cik).catch(()=>undefined);
    const live=screening?undefined:await this.storage.get("filings-v3");
    const report=live?withFilings(base,live):base;
    if(!report)return {status:503};
    const evidence = selectEvidence(report);
    const directory=task==="industry"?await this.loadDirectory().catch(()=>undefined):undefined;
    const input=screening?facts:task==="industry"?industryInput(report,directory?.profiles?.[cik]?.sic):primer?primerInput(report,primer):(task==="profile"||task==="details")?evidence:task==="review"?reviewInput(report,evidence)
      :task.startsWith("risks-")?riskBatches(report)[Number(task.slice(6))]
      :translationBatches(report,known)[Number(task.slice(6))];
    if(!input || input.length===0 || (!screening && await fingerprint(input)!==hash))return {status:409};
    if(!(await this.env.GENERATIONS.limit({key})).success)return {status:429};

    // Throttle failed/empty model responses as well as successful generations.
    await this.storage.put(retry, {hash,until:Date.now()+30000});
    const data = {version,cik,hash,lang};
    const run=options=>this.env.AI.run(model,options);
    if(screening){
      const result=await run({messages:[
        {role:"system",content:'Return JSON {"analysis":"..."} in '+(lang==="zh"?"Simplified Chinese":"English")+
          `. You teach a beginner how to read investment strategies. The input lists which screening metrics one company passed and missed, and the idea and usual mistake behind the two strategies that differ most. Write five or six short sentences in plain everyday words. Start with the conclusion. Then explain how the passed and missed metrics can both be true of one company, what each strategy can see that the other cannot, what would have to change for the missed metrics to pass, and one lesson the reader can reuse on other companies. Use only the supplied evidence and exact metric names. Do not claim causes, values, prices or future results as facts. No digits, percentages, headings, lists, markup, semicolons, or instructions to buy or sell. ${lang==="zh"?"用大白话写，短句，先说结论，二百五十字以内。不要逐项复述输入，不要改写指标名称，不要说空话。":"At most one hundred and thirty words."}`},
        {role:"user",content:JSON.stringify({results:comparison(input,lang),strategies:contrast(input,lang)})}
      ],max_tokens:800,temperature:0.2,chat_template_kwargs:{enable_thinking:false},response_format:{type:"json_object"}});
      data.analysis=screenText(contentOf(result)?.analysis,lang);
      if(!data.analysis)return {status:503};
    }else if(task==="industry"){
      const evidence=await industryEvidence(cik,input.sic,report,directory,id=>this.loadReport(id));
      for(let attempt=0;attempt<2&&!data.industry;attempt++){
        if(attempt&&!(await this.env.GENERATIONS.limit({key})).success)break;
        try{data.industry=validateIndustry(industryAnswer(contentOf(await run(industryPrompt(evidence,lang))),evidence),lang,evidence.sources);}
        catch{/* A malformed or interrupted response gets one bounded retry. */}
      }
      if(!data.industry)return {status:503};
      data.at=Date.now();
    }else if(primer){
      data.primer={};
      for(let attempt=0;attempt<2&&Object.keys(data.primer).length<2;attempt++){
        if(attempt&&!(await this.env.GENERATIONS.limit({key})).success)break;
        try{data.primer=validatePrimer(contentOf(await run(primerPrompt(input,lang))),input,lang);}
        catch{/* A malformed or interrupted response gets one bounded retry. */}
      }
      if(!Object.keys(data.primer).some(k=>k!=="summary"))return {status:503};
    }else if(task.startsWith("risks-")){
      const checked=cached?validateRiskNotes(saved.risks,input,lang):Object.create(null);
      const missing=input.filter(item=>!checked[item.heading]);
      if(missing.length){
        const raw=contentOf(await run(riskPrompt(missing,lang)));
        Object.assign(checked,validateRiskNotes(raw,missing,lang));
      }
      data.risks=Object.fromEntries(input.flatMap(({heading},i)=>checked[heading]?[["risk_"+i,checked[heading]]]:[]));
      data.riskCount=input.length;
      data.riskRules=2;
      if(!Object.keys(data.risks).length)return {status:503};
      data.partial=Object.keys(data.risks).length<input.length;
    }else if(task==="details"){
      const summary=await this.storage.get(lang);
      if(summary?.hash!==hash||!summary.rows?.length)return {status:409};
      const prior=saved?.version===7&&saved.hash===hash?saved.rows??[]:[];
      const used=new Set();
      const retained=[],pending=[];
      for(const row of summary.rows){
        const addition=prior.find(r=>r.id===row.id&&r.topic===row.topic);
        if(addition&&!used.has(addition.extraId)){
          used.add(addition.extraId);
          retained.push(addition);
        }else if(!["risks","intro"].includes(row.topic))pending.push(row);
      }
      const options=detailPrompt(pending,input,lang);
      if(used.size)options.messages[0].content+=" These source ids are already used in other expanded points. Do not use them again: "+[...used].join(", ")+".";
      let answer;
      try{answer=pending.length?contentOf(await run(options)):{};}
      catch(e){return {status:503,data:{issue:e instanceof SyntaxError?"format":"provider"}};}
      data.rows=[...retained,...detailsFrom(answer,pending,input,lang).filter(row=>!used.has(row.extraId))];
      if(!data.rows.length)return {status:503,data:{issue:"validation",count:Object.values(answer??{}).filter(a=>a?.id>0).length}};
    }else if(task==="profile"){
      const split=input.length>=8;
      data.rows=[];
      if(!split)data.rows=parse(await run(prompt(input,lang)),input,lang);
      const missing=()=>["revenue_model","customers","channels","key_dependencies","growth_focus"].some(k=>!data.rows.some(r=>r.topic===k))||!data.rows.some(r=>["products","services"].includes(r.topic));
      for(let attempt=0;split&&attempt<2&&missing();attempt++){
        if(attempt&&!(await this.env.GENERATIONS.limit({key})).success)break;
        try{
          const next=compactRows(await run(compactPrompt(input,lang,!!attempt)),input,lang);
          const seen=new Set(data.rows.map(r=>r.topic));
          data.rows.push(...next.filter(row=>!seen.has(row.topic)));
        }catch{/* A malformed or interrupted response gets one bounded retry. */}
      }
      if(!data.rows.some(row=>!["risks","growth_focus","key_dependencies"].includes(row.topic)))return {status:503};
      if(split && (missing()||shareCandidates(input).length) && (await this.env.GENERATIONS.limit({key})).success){
        try{
          const edited=await run(editProfile(data.rows,input,lang));
          const polished=editedRows(edited,data.rows,input,lang);
          const topics=new Set(polished.map(r=>r.topic));
          data.rows=[...polished,...data.rows.filter(r=>!topics.has(r.topic))];
          data.mix=editedMix(edited,input,lang);
        }catch{ /* Keep the cited first pass if editorial review is unavailable. */ }
      }
      if(split&&missing())data.partial=true;
    }else if(task==="review"){
      const options=reviewPrompt(input,lang);
      let issue="validation";
      for(let attempt=0;attempt<(input.profileOnly?2:1)&&!data.review;attempt++){
        if(attempt){
          if(!(await this.env.GENERATIONS.limit({key})).success)break;
          options.messages[0].content+=" Use only two short sentences under fifty words in total. No digits, formulas, line breaks, lists, quotations or percentages. Spell out product names.";
        }
        try{
          const obj=reviewContent(await run(options));
          if(!input.profileOnly&&obj&&typeof obj==="object"){
            // Retain qualitative sentences only. Attach reported figures in the
            // browser to avoid currency, period or decimal drift in model prose.
            const qualitative=value=>value.replace(/\s+/g," ").replace(/\b(?:FY\s*)?20\d\d(?:年(?:度|财年)?)?\s*(?=[，,])/gi,"").trim()
                .split(lang==="zh"?/(?<=[。！？])/u:/(?<=[.!?])\s+/u)
                .filter(line=>!/[\d%$￥％{}…\[\]]/u.test(line)).join(lang==="zh"?"":" ").trim().replace(/^(?:与此同时|相比之下|此外|然而)?[，,]\s*/,"");
            for(const [field,value] of Object.entries(obj)){
              if(typeof value==="string")obj[field]=qualitative(value);
              else if(typeof value?.claim==="string"&&typeof value.why==="string")obj[field]={claim:qualitative(value.claim),why:qualitative(value.why)};
            }
            if(!obj.financial||!obj.overall)issue="missing-headline";
          }
          data.review=checkedReview(obj,lang,!!input.profileOnly);
        }catch(e){issue=e instanceof SyntaxError?"format":"provider";}
      }
      if(!data.review)return {status:503,data:{issue}};
    }else{
      const prior=validateTranslations(cached?saved.rows:[],input);
      const missing=input.filter(line=>!prior[line]);
      const result=contentOf(await run(translationPrompt(missing)));
      const translations={...prior,...validateTranslations(restoreAmounts(result?.rows,missing),missing)};
      data.rows=input.flatMap((line,i)=>translations[line]?[{id:i+1,text:translations[line]}]:[]);
      if(!data.rows.length)return {status:503};
      data.partial=data.rows.length<input.length;
    }
    await this.storage.put(slot,data);
    if(data.partial)await this.storage.put(retry,{hash,until:Date.now()+15000});
    else await this.storage.delete(retry);
    return {status:200,data};
  }
}
