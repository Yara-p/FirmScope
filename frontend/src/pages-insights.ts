import type {Filings} from "./pages-research";
import {addsDetail} from "./pages-mix.ts";

export type Reading={drivers:string[];strategy?:string[];economics?:string[]};
export type RiskNote={title:string;core:string;exposure:string;impact:string;monitor:string};
export type RiskNotes=Record<string,RiskNote>;

// The original source remains unchanged for citations and digest checks.
export function investorVoice(value:string,symbol="The business"){
  if(!value)return value;
  const text=(/高尔夫|球杆|开球木|球道木/.test(value)?value.replace(/驱动器/g,"开球木杆"):value).trim().replace(/[；;]/g,s=>s==="；"?"。":". ").replace(/\bthe company\b/gi,(word)=>word[0]==="T"?"The business":"the business").replace(/(?:我们|本集团|本公司|该公司)的?/g,"")
    .replace(/(^|[。！？；，、]\s*)公司(?:的|方面)?/g,"$1")
    .replace(/^(?:公司|我司|本企业|集团)的?/,"").replace(/^是一家/,"一家").replace(/^是以/,"以").replace(/^是通过/,"通过")
    .replace(/^\s*[,，。]\s*/,"");
  if(!/\b(we|ours?|ourselves)\b/i.test(text))return text;
  return text.replace(/\bwe['’]re\b/gi,symbol+" is").replace(/\bwe['’]ve\b/gi,symbol+" has")
    .replace(/\bwe (are|have|do|rely|supply|sell|make|use|serve|face|generate|earn|provide|distribute|manufacture|produce|operate|offer|depend|expect|plan|intend|design|develop|market|focus|seek|believe|continue|invest|receive|manage|own|deliver|compete|derive)\b/gi,
      (_,v:string)=>symbol+" "+(({are:"is",have:"has",do:"does",rely:"relies",supply:"supplies",focus:"focuses"} as Record<string,string>)[v.toLowerCase()]??v.toLowerCase()+"s"))
    .replace(/\bwe\b/gi,symbol).replace(/\bourselves\b/gi,"itself").replace(/\bours?\b/gi,symbol+"’s");
}

export function riskBatches(data:Filings){
  const annual=data.narratives?.["10-K"];
  if(!annual||annual.accession!==data.filings.find(f=>f.form==="10-K")?.accession_number)return [];
  const headings=data.detail?.risks?.length?data.detail.risks:annual.topics.risks??[];
  const source=headings.filter(h=>!/^any of (?:the|these) risk factors/i.test(h)).map(heading=>({
    heading,body:(annual.riskDetails?.[heading]??[]).slice(0,8)
  }));
  const batches:(typeof source)[]=[];
  for(let i=0;i<source.length;i+=6)batches.push(source.slice(i,i+6));
  return batches;
}

export type RiskBatch=ReturnType<typeof riskBatches>[number];
export function validNote(value:unknown,lang:string,source:string,limit=500):value is string{
  if(typeof value!=="string"||value.length<4||value.length>limit||/[<>{}…\p{Cc}]|\.{3}|https?:|www\.|\b(?:we|ours?)\b|我们/iu.test(value))return false;
  if((lang==="zh")!==/\p{Script=Han}/u.test(value)||lang==="zh"&&/(?:[a-zA-Z]{2,} +){6}/.test(value))return false;
  const numbers=(s:string):string[]=>s.match(/\d+(?:[.,]\d+)*%?/g)??[];
  return numbers(value).every(n=>numbers(source).includes(n));
}
export function validateRiskNotes(raw:unknown,batch:RiskBatch,lang:string):RiskNotes{
  const result:RiskNotes=Object.create(null);
  for(const [i,{heading,body}] of batch.entries()){
    const entry=(raw as Record<string,RiskNote>)?.["risk_"+i];
    if(!entry)continue;
    const source=[heading,...body].join(" ");
    const {title,core,exposure,impact,monitor}=entry;
    if(![title,core,exposure,impact,monitor].every(s=>validNote(s,lang,source)&&!body.includes(s)&&s!==heading)
      ||[core,exposure,impact,monitor].some(s=>/[零一二三四五六七八九十百千万亿点\d]+\s*(?:万|亿|百万|千万)?(?:美|加|欧|港)元|百分之[零一二三四五六七八九十百]/.test(s))
      ||[exposure,impact,monitor].some(s=>/^(?:not disclosed|none|n\/a|未披露|暂无)/i.test(s))
      ||core===exposure||!addsDetail(title,exposure)||!addsDetail(exposure,impact)||!addsDetail(impact,monitor))continue;
    result[heading]={title:investorVoice(title),core:investorVoice(core),exposure:investorVoice(exposure),impact:investorVoice(impact),monitor:investorVoice(monitor)};
  }
  return result;
}
