import {validNote} from "./pages-insights.ts";
import {supplementReport} from "./pages-financial-notes.ts";
import {addsDetail} from "./pages-mix.ts";
import type {ProductShare} from "./pages-mix";
import type { Filings } from "./pages-research";

export const topics = ["intro", "revenue_model", "products", "services", "customers", "risks",
  "channels", "moat", "growth_focus", "key_dependencies", "competition", "recognition",
  "sales", "earnings", "operations"] as const;
export type Topic = typeof topics[number];
export type Evidence = { form:"10-K"|"10-Q"; accession:string; date:string; topic:Topic; line:string };
export type AiRow = { topic:Topic; id:number; text:string; extra?:string;extraId?:number;implication?:string };
export type Summary = { rows:AiRow[]; evidence:Evidence[]; mix?:ProductShare[] };

export function enrichRows(rows:AiRow[],raw:unknown,evidence:Evidence[],lang:string):AiRow[]{
  if(!Array.isArray(raw))return rows;
  return rows.map(row=>{
    const add=raw.find(x=>x?.id===row.id&&x?.topic===row.topic);
    if(!add||!Number.isInteger(add.extraId)||typeof add.extra!=="string")return row;
    const src=evidence[add.extraId-1],extra=add.extra.trim();
    if(!src||src.form!=="10-K"||src.topic==="risks"||extra.length>320||extra===src.line||
      (lang==="zh")!==/\p{Script=Han}/u.test(extra)||/[<>…\p{Cc}]|\.\.\.|https?:|www\./iu.test(extra)||
      !addsDetail(row.text,extra))return row;
    const numbers=(s:string):string[]=>s.match(/\d+(?:[.,]\d+)*%?/g)??[];
    if(numbers(extra).some(n=>!numbers(src.line).includes(n)))return row;
    const implication=add.implication;
    return {...row,extra,extraId:add.extraId,...(validNote(implication,lang,"",340)&&addsDetail(extra,implication)?{implication}:{})};
  });
}

export function withFilings(base:Filings|undefined,update:Filings):Filings{
  const annual=update.filings.find(f=>f.form==="10-K");
  const prior=base?.filings.find(f=>f.form==="10-K");
  const changed=!!annual && annual.accession_number!==prior?.accession_number;
  if(!update.filings.length || (prior?.filing_date && (!annual?.filing_date || annual.filing_date<prior.filing_date)))
    return {...base,through:base?.through??"",filings:base?.filings??[],checked:false};
  return supplementReport({...base,annualEnds:update.annualEnds,cash:update.cash,through:base?.through??"",filings:update.filings,narratives:update.narratives,
    checked:update.checked,incomplete:update.incomplete,annualChanged:changed,detail:changed?undefined:base?.detail},update.narratives?.["10-K"]?.notes);
}

// Identical selection and ordering in the browser and the Worker. Limit the
// prompt by sampling across topics and forms before adding additional examples.
export function selectEvidence(report:Filings): Evidence[] {
  const evidence:Evidence[] = [];
  const seen = new Set<string>();
  let budget = 13200;
  const annual=report.narratives?.["10-K"];
  const interim=report.narratives?.["10-Q"];
  const q=report.filings.find(f=>f.form==="10-Q");
  if(q?.filing_date && q.accession_number===interim?.accession && interim?.context){
    const lines=annual?interim.context.discussion.slice(0,4):
      [...interim.context.business,...interim.context.discussion];
    for(const line of lines){
      if(!line||seen.has(line)||line.length>Math.min(900,budget)||annual&&budget-line.length<11100)continue;
      evidence.push({form:"10-Q",accession:interim.accession,date:q.filing_date,topic:"operations",line});
      seen.add(line);budget-=line.length;
    }
  }
  const doc=report.filings.find(f=>f.form==="10-K");
  if(annual && (annual.context||annual.riskDetails||report.detail?.risks?.length) && doc?.filing_date && annual.accession===doc.accession_number){
    const add=(topic:Topic,line:string)=>{
      if(!line || seen.has(line)||line.length>Math.min(900,budget))return;
      seen.add(line);
      evidence.push({form:"10-K",accession:annual.accession,date:doc.filing_date!,topic,line});
      budget-=line.length;
    };
    const risks=report.detail?.risks?.length?report.detail.risks:annual.topics.risks??[];
    if(annual.topics.intro?.[0])add("intro",annual.topics.intro[0]);
    for(const line of risks.slice(0,6))add("risks",line);
    for(const line of (annual.context?.shares??[]).filter(s=>/principal source of|primary source of|generate.*from/i.test(s)).slice(0,2))add("revenue_model",line);
    for(const line of (annual.context?.shares??[]).filter(s=>/\d\s*%/u.test(s)).sort((a,b)=>b.split("%").length-a.split("%").length).slice(0,3))add("sales",line);
    for(const line of annual.context?.business??[])add("products",line);
    for(const line of Object.values(annual.riskDetails??{}).flat()
      .filter(s=>/facilit|production|manufacturer|rely |depend|sales from|generate.*revenue|supply/i.test(s)).slice(0,6))add("key_dependencies",line);
    for(const key of ["channels","growth_focus","customers","revenue_model","services"] as const)
      for(const line of annual.topics[key]?.slice(0,2)??[])add(key,line);
  }
  for(let index=0;index<4;index++){
    for(const topic of topics){
      for(const form of ["10-K","10-Q"] as const){
        const doc = report.filings.find(f=>f.form===form);
        const item = report.narratives?.[form];
        if(!doc || !item || doc.accession_number!==item.accession || !doc.filing_date)continue;
        const line = item.topics[topic]?.[index]?.trim();
        if(!line || seen.has(line) || line.length>Math.min(900,budget))continue;
        if(form==="10-K" && annual?.context?.business?.length && budget<3800)continue;
        seen.add(line);
        evidence.push({form,accession:item.accession,date:doc.filing_date,topic,line});
        budget-=line.length;
      }
    }
  }
  return evidence;
}

export async function fingerprint(evidence:unknown){
  const bytes = new TextEncoder().encode(JSON.stringify(evidence));
  const hash = await crypto.subtle.digest("SHA-256",bytes);
  return Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,"0")).join("");
}

// Negative checks only. A sales route must be explicit in the passage
// selected by the model. Never search the filing to invent a replacement.
export function supportsChannel(text:string, line:string){
  if(/赞助|提升品牌知名度|品牌大使|sponsors?hip|brand awareness|endorsements?|brand ambassadors?/i.test(text))return false;
  if(/software and services agreements with|gaming software and content provider|acquisition opportunities|supply chain capabilities|product innovations/i.test(line))return false;
  if(/电商|电子商务|网站|线上|在线销售|e[- ]?commerce|website|online/i.test(text)
    && !/e[- ]?commerce|website|online|internet|web[- ]?store/i.test(line))return false;
  if(/经销商|分销商|distributors?/i.test(text)&&!/distributors?|resellers?|dealers?/i.test(line))return false;
  if(/直销|直接向|direct(?:ly)? to/i.test(text)&&!/direct|own (?:stores|retail|website)/i.test(line))return false;
  return true;
}

// Cite exactly one supplied passage per statement. Never use AI for numeric
// tables. Reject unsupported figures, free-form links, and malformed output.
export function validatedRows(input:unknown, evidence:Evidence[], lang:"en"|"zh"):AiRow[]{
  if(!Array.isArray(input))return [];
  const rows:AiRow[]=[];
  for(const row of input.slice(0,24)){
    if(!row || !Number.isInteger(row.id) || !topics.includes(row.topic) || typeof row.text!=="string")continue;
    const source=evidence[row.id-1];
    const text=row.text.replace(/\s*[,，|｜]?\s*(?:source|quote|citation|出处|原文|来源)\s*[:：].*$/i,"").trim().replace(/\s*[|｜]\s*/g,lang==="zh"?"，":", ").replace(/^AI\s*[·•]\s*/i,"");
    if(!source || text.length<3 || text.length>280 || /…|\.{3}|[<>\n\r]|https?:|www\.|\p{Cc}/u.test(text))continue;
    if((lang==="zh")!==/\p{Script=Han}/u.test(text))continue;
    const numbers=(s:string):string[]=>s.match(/\d+(?:[.,]\d+)*%?/g)??[];
    if(numbers(text).some(n=>!numbers(source.line).includes(n)))continue;
    if(["earnings","operations","sales"].includes(row.topic)&&source.form!=="10-Q")continue;
    if(row.topic==="risks"&&source.topic!=="risks")continue;
    if(row.topic!=="risks" && source.topic==="risks")continue;
    if(row.topic==="intro"&&/(?:品牌| brand)[。.]?$/i.test(text)&&text.length<25)continue;
    if(["products","services"].includes(row.topic)&&(/^(?:[\w .-]+)(?:交易|收购| transaction| acquisition)[。.]?$/i.test(text)||
      /supplies a significant portion|prior to sale to our customers/i.test(source.line)))continue;
    if(row.topic==="key_dependencies"&&/segment (?:covering|including)/i.test(source.line)&&!/depend|rely|relies|supplie[rs]/i.test(source.line))continue;
    if(row.topic==="channels"&&!supportsChannel(text,source.line))continue;
    if(row.topic==="key_dependencies"&&/政治和主权风险|税收立法|销售额下降|sales (?:fell|declined)|sovereign risk/i.test(text))continue;
    // An affiliate's own customers are not necessarily the issuer's.
    if(row.topic==="customers"&&/^[A-Z][\w.-]+[’']s (?:core )?business (?:relies|depends)/.test(source.line)
      &&evidence.some(e=>/\bwe (?:sell|supply) .{1,110}\bto (?:[\w-]+ ){0,3}(?:utilities|customers|consumers|manufacturers|retailers|businesses)/i.test(e.line)))continue;
    if(row.topic==="customers"&&/professional success|adoption by most|brand ambassador|endorsement deal|sponsorship agreement/i.test(source.line))continue;
    if(row.topic==="customers"&&/dedicated golfers?/i.test(source.line)&&!/professional golfers?/i.test(source.line)&&/职业|专职|professional golfers?/i.test(text))continue;
    if(row.topic==="customers"&&(/\d+%|会员年费|membership fee (?:is|of)|\$\d+/.test(text)))continue;
    if(row.topic==="revenue_model"&&/营收增长|收入增长|增幅|grew by|revenue (?:increased|decreased)/i.test(text))continue;
    if(row.topic==="key_dependencies"&&rows.some(r=>r.id===row.id&&r.topic==="customers")&&!/depend|rel(?:y|ies)|concentrat|require|provided by/i.test(source.line))continue;
    if(row.topic==="customers" && /^(?:through |via |通过)|间接销售通过|合作伙伴网络/u.test(text))continue;
    if(row.topic==="services" && /向消费者销售产品|产品教育|via (?:our )?ecommerce/i.test(text))continue;
    if(row.topic==="services" && /advertising campaigns|marketing strategy|product education|merchandising/i.test(source.line))continue;
    if(["products","services","customers","channels"].includes(row.topic)&&/^(?:we believe |our mission|we seek to )/i.test(source.line)&&!/target market|sell to|offer |customers include/i.test(source.line))continue;
    if(text.length>(lang==="zh"?(["intro","revenue_model"].includes(row.topic)?120:65):185))continue;
    if(rows.some(r=>r.text===text || (r.id===row.id && r.topic===row.topic)))continue;
    if(rows.filter(r=>r.topic===row.topic).length>=(row.topic==="intro"?1:row.topic==="risks"?6:3))continue;
    const extra=typeof row.extra==="string"?row.extra.trim():"";
    const newFigure=numbers(extra).some(n=>!/^20\d\d$/.test(n)&&!numbers(text).includes(n));
    const useful=newFigure&&addsDetail(text,extra)&&extra.length<=245&&!/[<>…\n]|\.\.\.|https?:|www\.|\p{Cc}/iu.test(extra)&&
      (lang==="zh")===/\p{Script=Han}/u.test(extra)&&numbers(extra).every(n=>numbers(source.line).includes(n))&&
      !rows.some(r=>r.text===extra||r.extra===extra)&&extra!==source.line;
    rows.push({id:row.id,topic:row.topic,text,...(useful?{extra}:{})});
  }
  return rows;
}
