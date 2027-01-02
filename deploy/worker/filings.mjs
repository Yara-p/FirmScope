import {researchPassages,riskSections} from "./reading.mjs";
import {financialNotes} from "./financial-notes.mjs";
import {annualSegments} from "./segments.mjs";
import {primerPassages} from "./primer.mjs";
// Raise this when a filing has to be read again to fill new fields.
export const parserVersion=10;
// Retrieve only regulator-selected primary documents, never client-supplied URLs.
const annual=new Set(["10-K","20-F","40-F"]);
// Even without a normalized statement table, use actual annual reporting
// dates from submissions. Never infer a December year-end from the filing date.
export function fiscalPeriods(recent){
  const dates=new Set();
  for(const [i,form] of (recent?.form??[]).entries()){
    const d=recent.reportDate?.[i];
    if(annual.has(form)&&/^\d{4}-\d\d-\d\d$/.test(d)&&d<=recent.filingDate[i]&&Date.parse(d)+86400000<=Date.now()&&
      Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d&&Date.now()-Date.parse(d)<5*366*86400000)dates.add(d);
  }
  return [...dates].sort().slice(-3);
}

export function latestDocuments(cik, recent, indexed=[]){
  const docs=new Map();
  function accept(doc){
    const type=doc.reportedForm??doc.form;
    if(!annual.has(type)&&type!=="10-Q")return;
    const form=annual.has(type)?"10-K":"10-Q";
    const acc=doc.accession_number, date=doc.filing_date;
    if(!/^\d{10}-\d{2}-\d{6}$/.test(acc)||!/^\d{4}-\d\d-\d\d$/.test(date))return;
    const prefix="https://www.sec.gov/Archives/edgar/data/"+Number(cik)+"/"+acc.replaceAll("-","")+"/";
    const file=doc.document?.split("/").pop();
    if(!file||!/^[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*\.html?$/i.test(file)||doc.document!==prefix+file)return;
    if((docs.get(form)?.filing_date??"")>date)return;
    docs.set(form,{form,reportedForm:type,filing_date:date,accession_number:acc,document:doc.document,url:doc.document,primary:doc.primary??doc.document,period:doc.period});
  }
  for(const doc of indexed)accept(doc);
  for(let i=(recent?.form?.length??0)-1;i>=0;i--){
    const acc=recent.accessionNumber[i];
    if(!acc)continue;
    accept({form:recent.form[i],filing_date:recent.filingDate[i],accession_number:acc,period:recent.reportDate?.[i],
      document:"https://www.sec.gov/Archives/edgar/data/"+Number(cik)+"/"+acc.replaceAll("-","")+"/"+recent.primaryDocument[i]});
  }
  return [...docs.values()].filter(d=>d.form!=="10-Q"||d.filing_date>(docs.get("10-K")?.filing_date??""));
}

const entities={nbsp:" ",amp:"&",quot:'"',apos:"'",rsquo:"’",ndash:"–",mdash:"—",lt:"<",gt:">"};
function plain(html){
  return html.replace(/<(ix:header|script|style)\b[^>]*>[\s\S]*?<\/\1>/gi," ")
    .replace(/<\/(?:p|div|li|tr|h[1-6])\s*>|<br\b[^>]*>/gi,"\n").replace(/<\/td>/gi," ").replace(/<[^>]{1,12000}>/g,"")
    .replace(/&(#x[\da-f]+|#\d+|\w+);/gi,(m,key)=>{
      if(key[0]!=="#")return entities[key]??" ";
      const n=Number(key.slice(1).replace(/^x/i,"0x"));
      return n>0&&n<=0x10ffff?String.fromCodePoint(n):" ";
    }).split(/\n+/).map(s=>s.replace(/\s+/g," ").trim()).filter(Boolean);
}
const sentences=blocks=>[...new Set(blocks.flatMap(s=>s.split(/(?<!Inc\.|Corp\.|U\.S\.)(?<=[.!?]) +(?=[A-Z])/))
  .filter(s=>s.length>=38&&s.length<=880&&/[a-z]{3}/i.test(s)&&!/(?:table of contents|forward.looking statements|incorporated by reference|see note |refer to note |the following table)/i.test(s)))];
function sectionBlocks(blocks,start,end,running=false){
  let best=[],part;
  for(const line of blocks){
    // Page headers can repeat the item title within a section.
    if(start.test(line)){if(!part||!running)part=[];continue;}
    if(!part)continue;
    if(end.test(line)){part=undefined;continue;}
    part.push(line);
    if(part.length>best.length)best=part;
  }
  return best;
}
const section=(...args)=>sentences(sectionBlocks(...args));
function select(lines,patterns,count=2){
  const out=new Set();
  for(const re of patterns)for(const line of lines.filter(s=>re.test(s)).slice(0,count))out.add(line);
  return [...out];
}
export function extractDocument(html,doc,cik,preferred=[]){
  const blocks=[];
  const marked=plain(html.replace(/<(?:b|strong)\b[^>]*>|<[^>]{0,800}font-(?:weight:\s*(?:[789]00|bold)|style:\s*italic)[^>]*>/gi,s=>s+"§"));
  const raw=marked.map(s=>s.replaceAll("§","").trim()).filter(Boolean);
  for(const line of raw){
    // Some issuers publish one positioned div for each printed line.
    const prior=blocks.at(-1);
    if(prior?.length>=45 && prior.length<900 && !/[.!?:]$/.test(prior) &&
        !/^item\s*\d/i.test(line) && /^[a-z]|^[A-Z][a-z]/.test(line) && line.length>10)
      blocks[blocks.length-1]+=" "+line;
    else blocks.push(line);
  }
  const foreign=doc.reportedForm==="20-F",quarter=doc.form==="10-Q";
  const md=section(blocks,foreign?/^item\s*5\b/i:quarter?/^item\s*2\b/i:/^item\s*7\b/i,
    foreign?/^item\s*6\b/i:quarter?/^item\s*3\b/i:/^item\s*(7a|8)\b/i);
  const item1=quarter?[]:sectionBlocks(blocks,foreign?/^item\s*4\b/i:/^item\s*1\b/i,foreign?/^item\s*(4a|5)\b/i:/^item\s*(1a|2)\b/i,true);
  let lines=quarter?md:sentences(item1);
  let primer=primerPassages(item1);
  // Some issuers drop the item numbers. Use descriptive paragraphs from the whole
  // report and let the relevance ranking choose among them.
  if(!quarter&&primer.length<8)primer=primerPassages(blocks.filter(s=>s.length<=90||s.length>110&&/\b(?:we|our|the company)\b/i.test(s)&&/\b(?:customers?|franchis|products?|services?|brands?|compet|suppl|strateg|distribut|revenue)/i.test(s)&&
    !/\b(?:fair value|accounting|auditor|impairment|lawsuit|deferred|derivative|lease liabilit|share.based|goodwill|could|may not)\b/i.test(s)));
  if(!lines.length)lines=sentences(blocks).filter(s=>/\b(?:we (?:are|develop|sell|produce|operate|provide|market|offer)|our (?:business|products?|customers|services)|reportable segments|the company (?:is|designs|provides|offers|operates))\b/i.test(s));
  const risks=section(blocks,foreign?/^(item\s*3\b|(?:d\.\s*)?risk factors)/i:/^item\s*1a\b/i,foreign?/^item\s*4\b/i:/^item\s*(1b|1c|2)\b/i);
  if(doc.reportedForm==="40-F"&&!risks.length){
    risks.push(...sentences(blocks).filter(s=>/could (?:result|cause|adversely|impact|lead|affect)|may (?:result|not be able|be unable|adversely)|we are subject to/i.test(s)));
  }
  const candidates=select(risks.filter(s=>s.length<=320&&!/^any of (?:the|these) risk factors|^a number of risk factors/i.test(s)&&/\b(may|could|might|adverse|unable)\b/i.test(s)),
    [/compet|customer|demand/i,/supply|manufactur|depend/i,/security|privacy/i,/regulat|law/i,/financial|credit|liquidity/i,/operations/i],1);
  const {headings,details:riskDetails}=riskSections(marked,preferred,candidates);
  const research=researchPassages(raw,md,quarter);
  // A cross-reference in Item 4 is not a description of operations.
  // Financial statement notes often give the actual customer contract.
  const all=sentences(blocks).filter(s=>!/\b(?:our website|committee|this (?:annual )?report|directors?|shareholder meeting|pension plan|non-gaap|audit fees|voting rights)\b/i.test(s)).filter(s=>!/(incorporated (?:herein )?by reference|refer to (?:point|item)|^its strategy|see chapter|starting on page|significant accounting policies)/i.test(s));
  const businessFacts=select(all,[
    /(?:provides?|offer(?:ing|s)?|sells?|deliver(?:s|ing)?) .{0,50}(?:life insurance|insurance and|asset management|health (?:and|insurance)|financial protection|analytics and decision|electricity|nuclear fuel)|(?:leading|largest|global) (?:provider|producer|supplier) of/i,
    /(?:customers? (?:are|include|in |across|through|with )|(?:serves?|protects?|helps?) .{0,40}(?:customers|businesses|families)|individuals and families|policyholders|dedicated golfer|target customers|professional and business customers|(?:nuclear|electric) utilities)/i,
    /(?:distribution (?:partners|channels|network)|bancassurance (?:partners|distribution|channel)|through (?:our )?(?:agents|banks|a network)|agency (?:force|channel)|long.term (?:contracts?|sales)|online platforms?|provided almost exclusively|direct sales force|direct and indirect distribution)/i,
    /(?:earn|generate|receive|derive|collect|charge).{0,65}(?:management fees|subscriptions|sales of|premiums)|(?:revenue|sales) .{0,50}(?:subscription|contract|commission)|under (?:long.term|supply) contracts/i,
    /(?:our strategy is|we (?:intend|plan|aim) to|our strategic priorities|expand(?:ing)? (?:our|the|distribution|bancassurance)|we (?:continue to )?invest in|we (?:are )?(?:rely|depend|dependent))\b/i,
    /(?:depend(?:ent|s)? (?:upon|on)|rely on|reliance on|supply of|supply disruptions|partnerships with|access to (?:data|supplies)|retention of agents)/i
  ],4).filter(s=>!/(?:receivable|deferred tax|employee benefits|sensitivity analysis|contractual service margin|provision for|credit loss|compensation|remuneration|share.based|adoption by most|subsidiaries of|references to|annual general meeting)/i.test(s));
  const contracts=select(all,[
    /(?:we|the company|the group) (?:generate|derive|earn)(?:s)? (?:the majority of (?:our |its )?)?(?:revenues?|net sales) from|principal source of (?:our )?revenues?|production and sale of|gross gaming revenue \(|total wagers less payouts/i,
    /segment (?:covering|including|includes|comprises|encompasses)|products and services (?:are|include)|revenues? (?:consist|aris|are derived|is derived)|our business consists/i,
    /we (?:sell|distribute|market|supply) (?:our|to|through)|customers include|our (?:principal|main|largest) customers|through (?:our |a )?(?:network of|sales channels|channel partners|stores|dealers)|online (?:platform|sports betting|casino) (?:and |to )?customers/i,
    /(?:sale|sales) of (?:oil|petroleum|crude|refined|natural gas|products and services)|monthly (?:subscription|fees)|mobile and fixed|postpaid and prepaid|fixed and mobile|security subscriptions and/i,
    /(?:depend|rely) (?:heavily |primarily )?on (?:our |the )?(?:suppli|third part|license|network|technology|infrastructure|availability)|our strategy (?:is|focuses|includes)/i
  ],3);
  lines=lines.filter(s=>!/(?:incorporated (?:herein )?by reference|starting on page|initially incorporated|was incorporated|^its strategy)/i.test(s));
  const core=select(all,[
    /we (?:are (?:principally engaged|a global)|generate revenue from|derive our revenues|sell our production|offer our (?:clients|customers))|our revenue is therefore calculated|our products and services are sold|segment (?:covering|including)|segment (?:which )?(?:produces|is responsible)/i,
    /(?:our|the) (?:website|online platform|distribution network|sales channels|retail stores)|(?:available|offered|accessible) (?:to .{0,40})?(?:via|through|on) (?:our|a|the)|through (?:websites|mobile|apps)|directly to (?:our|customers|consumers)|mobile applications? and|online sports betting and (?:online )?casino/i,
    /sales? of (?:refined|petroleum|electricity|gas and)|sells? (?:its|the) (?:production|products)|contract[s]? (?:for|to) (?:supply|sell|deliver)|our (?:key|primary|major|main) (?:product|customer|market)|we (?:intend|plan) to (?:develop|expand|invest)/i
  ],5);
  const sample=select(lines,[/we (are|offer|operate|sell)|the company (is|operates)/i,/products? include|services include|product lines|our brands|portfolio of/i,
    /customers|end.users|target market|consumers/i,/distribution|direct.to|retailers|resellers|ecommerce/i,
    /sales of|sales from|revenue from|subscription|royalties|licensing/i,/reportable segments|business segments/i,
    /strateg|we (intend|plan|expect) to|investing in|expansion/i,/we (rely|depend)|sole supplier|key supplier/i],3);
  const discussion=select(md.filter(s=>/due to|driven by|because|offset by|reflecting|resulted from/i.test(s)),
    [/cash flows?|operating activities/i,/sales|revenue/i,/operating (income|expenses)|margin/i,/volume|pricing/i,/capital expenditures/i],1);
  const shares=[...new Set([...lines,...md])].filter(s=>!/^(these|those|this|such|they)\b|expenses|doubtful accounts/i.test(s)&&/\d\s*%/.test(s)&&/revenues?|net sales|total sales/i.test(s)&&/represent|account|contribut|compris/i.test(s)).slice(0,8);
  const fees=select(all,[/\b(?:we|our businesses|the group) (?:receive|collect)s? premiums and pay claims/i,/\b(?:we|the group) (?:also )?receives? (?:asset )?management fees|fee income is linked to the market value of funds under management/i],1);
  const business=[...new Set([...fees,...businessFacts.slice(0,14),...core.slice(0,8),...businessFacts.slice(14),...core,...contracts,...sample,...lines.slice(0,10)])].filter(s=>!/website (?:or|is)|report may include|terms of reference|shareholders on|shareholder value|accounting firm|critical audit|registered with the public|^according to|starting on pages?|incorporated (?:herein )?by reference|see also|general and administrative expenses/i.test(s)).slice(0,38);
  // Retain the geographic qualifier on bullets in regional strategy panels.
  // Stop at the next heading and never carry a region across the document.
  const regions={};
  for(const [i,line] of blocks.entries()){
    if(!/^(?:Africa|Asia|Europe|North America|South America|Latin America|India|Singapore|China|Hong Kong|Indonesia|Malaysia)$/.test(line)||
      !/^(?:Demand drivers|Market overview|Growth drivers)$/i.test(blocks[i+1]))continue;
    for(const bullet of blocks.slice(i+2,i+15)){
      if(!/^[–•—-]/.test(bullet)&&!/^Our (?:strategy|platform to execute)$/i.test(bullet))break;
      if(business.includes(bullet))regions[bullet]=line;
    }
  }
  return {accession:doc.accession_number,groups:!quarter&&cik?annualSegments(html,cik,doc).map(g=>({...g,source:doc.document})):[],topics:{intro:business.slice(0,1),risks:headings},riskDetails,
    context:{business,discussion,research,shares,...(quarter?{}:{primer}),...(Object.keys(regions).length?{regions}:{})}};
}

async function get(env,url,json=false){
  if(env.readSEC)return env.readSEC(url,json);
  const agent=env.SEC_USER_AGENT?.trim();
  if(!agent||!/^[\x20-\x7e]+$/.test(agent))throw Object.assign(Error(),{reason:"contact"});
  const res=await fetch(url,{headers:{"User-Agent":agent},redirect:"manual",signal:AbortSignal.timeout(10000)});
  if(!res.ok||!res.body)throw Object.assign(Error(),{reason:"http-"+res.status});
  const reader=res.body.getReader(),decoder=new TextDecoder();
  let bytes=0,text="";
  for(;;){
    const {value,done}=await reader.read();
    if(done)break;
    if((bytes+=value.byteLength)>20_000_000){await reader.cancel();throw Error("Filing exceeds limit");}
    text+=decoder.decode(value,{stream:true});
  }
  text+=decoder.decode();
  return json?JSON.parse(text):text;
}

// 40-F commonly has only the inline contexts in the cover document and
// the actual accounts in a 99-series exhibit. Restrict to the same accession.
export function exhibitLinks(index,doc,narrative=false){
  const base=new URL(".",doc.primary??doc.document);
  return [...index.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)].flatMap(([,row])=>{
    if(narrative?!/EX-99\.1\b/i.test(row)||/iXBRL/i.test(row):!/EX-(?:99|15)\.\d+/i.test(row)||!/iXBRL/i.test(row))return [];
    const href=row.match(/href="([^"]+\.htm[l]?)"/i)?.[1]?.replace(/^\/ix\?doc=/,"");
    if(!href||!href.startsWith(base.pathname))return [];
    const file=href.slice(base.pathname.length);
    return /^[\w.-]+\.html?$/i.test(file)?[base.href+file]:[];
  }).slice(0,3);
}
async function readFiling(env,doc,cik,ends,preferred){
  const primary=doc.primary??doc.document;
  const html=await get(env,primary);
  const canadian=doc.reportedForm==="40-F";
  if(canadian||doc.reportedForm==="20-F"&&!/name=["'](?:ifrs-full:Revenue|us-gaap:Revenue)/i.test(html)&&/Exhibit(?:\s|&#160;|&nbsp;)+15\./i.test(html)){
    const index=await get(env,new URL(doc.accession_number+"-index.htm",primary).href);
    for(const url of exhibitLinks(index,doc)){
      const exhibit=await get(env,url);
      if(!/name=["'](?:ifrs-full:Revenue|us-gaap:Revenue)/i.test(exhibit))continue;
      let narrative=canadian?exhibit:html;
      // Canadian annual information forms often hold the operating discussion.
      const info=canadian&&exhibitLinks(index,doc,true)[0];
      if(info){
        const supplement=await get(env,info).catch(()=>"");
        if(/annual information form/i.test(supplement)){
          narrative=supplement;
          doc.narrativeDocument=info;
        }
      }
      const item=extractDocument(narrative,doc,undefined,preferred);
      item.groups=annualSegments(html+exhibit,cik,doc).map(g=>({...g,source:url}));
      doc.accountsDocument=url;
      doc.document=doc.narrativeDocument??(canadian?url:primary);
      return item;
    }
  }
  const item=extractDocument(html,doc,cik,preferred);
  if(doc.reportedForm==="10-K")item.notes=financialNotes(html,cik,doc,ends);
  return item;
}

export async function refreshFilings(env,cik,base,prior){
  const issues={};
  const reason=e=>/^http-\d{3}$|^contact$/.test(e?.reason)?e.reason:e instanceof SyntaxError?"format":e?.name==="TimeoutError"?"timeout":"request";
  let recent;
  try{
    const sub=await get(env,"https://data.sec.gov/submissions/CIK"+cik+".json",true);
    if(Number(sub.cik)===Number(cik))recent=sub.filings.recent;
  }catch(e){issues.submissions=reason(e);}
  const filings=latestDocuments(cik,recent,[...base.filings,...prior?.filings??[]]);
  const ends=recent?fiscalPeriods(recent):prior?.annualEnds??[];
  const narratives={};
  let incomplete=false;
  for(const doc of filings){
    const kind=doc.form;
    const saved=[!prior?.issues?.[kind]&&prior?.parser===parserVersion?prior?.narratives?.[kind]:undefined,base.narratives?.[kind]].find(x=>x?.accession===doc.accession_number);
    if((doc.reportedForm!=="10-K"||saved?.notes)&&saved?.context?.business?.length&&saved.context.research&&saved.context.shares&&(kind!=="10-K"||saved.context.primer)&&(!prior||prior.parser===parserVersion)){
      narratives[kind]=saved;
      const cachedDoc=prior?.filings?.find(x=>x.accession_number===doc.accession_number);
      if(cachedDoc?.primary===doc.primary)Object.assign(doc,{document:cachedDoc.document,accountsDocument:cachedDoc.accountsDocument});
      continue;
    }
    try{
      const item=env.extractSEC&&doc.form===doc.reportedForm?await env.extractSEC(cik,doc,base.detail?.accession===doc.accession_number?base.detail.risks:null):await readFiling(env,doc,cik,ends,
        kind==="10-K"?(base.detail?.accession===doc.accession_number&&base.detail?.risks?.length?base.detail.risks:saved?.topics?.risks):[]);
      if(!item.context.business.length&&!item.context.discussion.length&&!Object.values(item.topics).some(rows=>rows.length))throw Error("Missing evidence");
      narratives[kind]=saved?{...saved,...item,groups:item.groups?.length?item.groups:saved.groups,context:item.context,riskDetails:{...saved.riskDetails,...item.riskDetails},
        topics:{...item.topics,...saved.topics,risks:item.topics.risks?.length?item.topics.risks:saved.topics.risks}}:item;
    }catch(e){
      issues[kind]=reason(e);
      incomplete=true;
      const fallback=saved??prior?.narratives?.[kind];
      if(fallback?.accession===doc.accession_number)narratives[kind]=fallback;
    }
  }
  const annualDoc=filings.find(d=>d.reportedForm==="10-K");
  const notes=narratives["10-K"]?.notes;
  const snapshot=notes?.years?.[annualDoc?.period];
  let cash;
  if(snapshot?.combined>=snapshot?.restricted)cash={period:annualDoc.period,accession:notes.accession,combined:snapshot.combined,restricted:snapshot.restricted};
  // Most balance sheets have two columns. Only fetch the preceding annual
  // filing when the oldest displayed year is missing a balance.
  const oldest=ends[0];
  if(notes&&recent&&ends.length===3&&!notes.comparative&&base.financials?.rows.some(r=>
    ["total_debt","net_debt","cash_and_short_term_investments"].includes(r.metric_id)&&
    r.cells.some(c=>c.period_end===oldest&&c.value==null))){
    const previous=latestDocuments(cik,{...recent,form:recent.form.map((f,i)=>recent.reportDate?.[i]===ends[1]?f:"")})
      .find(d=>d.reportedForm==="10-K");
    if(previous)try{
      const priorNotes=financialNotes(await get(env,previous.document),cik,previous,ends);
      const more=priorNotes?.years[oldest];
      if(more){
        const primaryValues=notes.years[oldest]??{};
        notes.years[oldest]={...more,...primaryValues};
        notes.comparative={fields:Object.keys(more).filter(k=>!Object.hasOwn(primaryValues,k)),end:oldest,document:previous.document,accession:previous.accession_number};
      }
    }catch{/* No estimate for a year without evidence. */}
  }
  return {cik,parser:parserVersion,annualEnds:ends,filings,narratives,cash,issues,checked:!!recent,incomplete,at:Date.now()};
}
