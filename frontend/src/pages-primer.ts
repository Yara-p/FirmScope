import {investorVoice} from "./pages-insights.ts";
import type {Filings} from "./pages-research";

// Whole paragraphs of the annual business section, in filing order. Each one
// carries the heading it was printed under, so a product stays attached to its line.
export type Passage=[heading:string,text:string];
export const primerParts={
  business:["model","products","customers","channels"],
  outlook:["competition","dependencies","strategy"]
} as const;
export type PrimerPart=keyof typeof primerParts;
export type PrimerKey=typeof primerParts[PrimerPart][number];
// effect: what happens if a dependency fails, or how an initiative is meant to pay off.
// check: the reported line that would show whether an initiative works.
export const primerFields:Record<PrimerKey,readonly ("detail"|"effect"|"check")[]>={
  model:["detail"],products:["detail"],customers:["detail"],channels:["detail"],competition:["detail"],
  dependencies:["detail","effect"],strategy:["detail","effect","check"]
};
export type PrimerItem={title:string;detail:string;effect?:string;check?:string;ids:number[]};
export type Primer={summary?:string}&Partial<Record<PrimerKey,PrimerItem[]>>;

function annual(data:Filings){
  const doc=data.narratives?.["10-K"];
  return doc&&doc.accession===data.filings.find(f=>f.form==="10-K")?.accession_number?doc:undefined;
}

export function primerInput(data:Filings,part:PrimerPart){
  const doc=annual(data),context=doc?.context;
  const passages:Passage[]=[...context?.primer??[]];
  if(!doc||passages.length<4)return;
  const group=doc.groups?.find(g=>g.axis==="product")??doc.groups?.[0];
  const lines=group?.rows.filter(r=>r.revenue>0).sort((a,b)=>b.revenue-a.revenue).slice(0,10).map(r=>r.name)??[];
  if(part==="outlook"){
    const add=(heading:string,rows:string[]=[])=>{for(const text of rows)if(!passages.some(p=>p[1].includes(text)))passages.push([heading,text]);};
    // Routine treasury and lending activity is not a plan for the business.
    add("Strategy",context?.research?.strategy?.filter(s=>!/asset-liability|held-for-investment|investment securities|securities portfolio/i.test(s)));
    add("Operating terms",context?.research?.economics);
    const exposed=Object.entries(doc.riskDetails??{}).filter(([h])=>/depend|rel(?:y|iance)|suppl|limited number|third.part|key personnel|concentrat|single|facilit/i.test(h)).slice(0,6);
    for(const [heading,rows] of exposed)add(heading,rows.slice(0,3));
  }
  return {part,lines,passages};
}
export type PrimerInput=NonNullable<ReturnType<typeof primerInput>>;

const numbers=(s:string):string[]=>s.match(/\d+(?:[.,]\d+)*%?/g)??[];
const common=/^(?:ai|it|api|saas|paas|iaas|b2b|b2c|d2c|dtc|oem|odm|app|apps|etf|r&d|gpu|cpu|usd|ceo|erp|crm|iot|pbm|reit)$/i;

// Title and detail may only use names and figures printed in the filing. A figure
// missing from the cited paragraph must come from another one, which is then cited.
// A sentence with an unknown name or figure is removed without losing the rest.
export function validatePrimer(raw:unknown,input:PrimerInput,lang:string):Primer{
  const result:Primer={};
  const data=(raw??{}) as Record<string,unknown>;
  const text=input.passages.map(p=>p.join(" ")),corpus=text.join(" ").toLowerCase();
  const figures=text.map(numbers);
  const plain=(s:unknown,limit:number):s is string=>typeof s==="string"&&s.trim().length>=3&&s.length<=limit&&
    !/[<>{}…\p{Cc}]|\.{3}|https?:|www\.|\[amount\]/iu.test(s)&&(lang==="zh")===/\p{Script=Han}/u.test(s)&&
    !(lang==="zh"&&/(?:[a-zA-Z]{2,} +){8}/.test(s));
  const named=(s:string)=>lang!=="zh"||(s.match(/[A-Za-z][A-Za-z0-9&'’-]{2,}/g)??[]).every(w=>common.test(w)||corpus.includes(w.toLowerCase()));
  function cite(s:string,ids:number[]){
    for(const n of numbers(s)){
      if(ids.some(id=>figures[id-1].includes(n)))continue;
      const found=figures.flatMap((list,i)=>list.includes(n)?[i+1]:[]);
      if(!found.length||n.length<2)return false;
      ids.push(found.reduce((a,b)=>Math.abs(b-ids[0])<Math.abs(a-ids[0])?b:a));
    }
    return true;
  }
  if(plain(data.summary,260)&&named(data.summary)&&!numbers(data.summary).length)result.summary=investorVoice(data.summary.trim());
  const seen=new Set<string>();
  for(const key of primerParts[input.part]){
    const items:PrimerItem[]=[];
    for(const entry of Array.isArray(data[key])?(data[key] as Record<string,unknown>[]).slice(0,7):[]){
      const ids=(Array.isArray(entry?.ids)?entry.ids:[]).filter((id):id is number=>Number.isInteger(id)&&!!text[id-1]).slice(0,4);
      const title=entry?.title;
      const detail=typeof entry?.detail==="string"?entry.detail.trim().split(lang==="zh"?/(?<=[。！？])/u:/(?<=[.!?])\s+(?=[A-Z])/)
        .filter(s=>named(s)&&cite(s,ids)).join(lang==="zh"?"":" "):"";
      if(!ids.length||!plain(title,lang==="zh"?60:120)||detail.length<16||!plain(detail,lang==="zh"?420:760)||seen.has(title)||!named(title)||!cite(title,ids))continue;
      const extra:Partial<PrimerItem>={};
      for(const field of primerFields[key]){
        if(field==="detail")continue;
        const value=entry[field];
        // Interpretation never introduces a figure of its own.
        // A check has to say what result would count for or against the plan.
        if(field==="check"&&!/如果|若|是否|一旦|\b(?:if|whether|when)\b/i.test(String(value)))continue;
        if(plain(value,lang==="zh"?300:560)&&!numbers(value).length&&named(value))extra[field]=investorVoice(value.trim());
      }
      seen.add(title);
      items.push({title:investorVoice(title.trim()).replace(/[。.]$/,""),detail:investorVoice(detail.trim()),ids:[...new Set(ids)],...extra});
    }
    if(items.length)result[key]=items;
  }
  return result;
}
