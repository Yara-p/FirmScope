import type {Evidence} from "./pages-evidence";

type Qualifier="near"|"over"|"under"|"about"|"exact"|"atLeast"|"atMost";
export type ProductShare={id:number;index:number;label:string;examples:string;year:string;value:number;qualifier:Qualifier;basis?:string};
const terms:Record<string,Qualifier>={nearly:"near",almost:"near","more than":"over",over:"over","in excess of":"over",
  "less than":"under",under:"under",about:"about",roughly:"about",approximately:"about","at least":"atLeast","at most":"atMost"};

// The model names categories only. The percentage, boundary and period are
// taken from the exact sentence and never inferred by subtraction.
export function shareCandidates(evidence:Evidence[]){
  return evidence.flatMap(({line,form,date},i)=>{
    if(form!=="10-K"||/^(?:these|those|they|such|this)\b/i.test(line)||!/(?:net sales|total sales|revenues?)/i.test(line)||
      !/represent|account|contribut|compris/i.test(line)||
      !/\b(?:products?|goods|software|hardware|services?|subscriptions?|licenses?|licensing|merchandise|recurring|fabrication|equipment|devices?|systems?|solutions?|supplies|fees|maintenance|platforms?)\b/i.test(line)||
      /respectively|%\s*(?:,|and|or)\s*\d|geographic|customers? (?:account|represent)|operating income|growth|grew |increase[ds]? by|decrease[ds]? by|margin|forecast|expect|projected|percentage points/i.test(line))return [];
    const years=[...new Set(line.match(/\b20\d\d\b/g))];
    if(years.length!==1||Number(years[0])<Number(date.slice(0,4))-1||Number(years[0])>Number(date.slice(0,4)))return [];
    return [...line.matchAll(/(in excess of|more than|less than|at least|at most|over|under|nearly|almost|roughly|about|approximately)?\s*(\d{1,3}(?:\.\d+)?)\s*%\s+of\s+(?:(?:our|the|company’s|company's|consolidated|total|annual|net|worldwide|global)\s+)*(?:sales|revenues?)\b/gi)]
      .flatMap(([match,term,n],index)=>Number(n)>0&&Number(n)<=100?[{id:i+1,index,year:years[0],value:Number(n),qualifier:terms[term?.toLowerCase()]??"exact" as Qualifier,match,line}]:[]);
  }).sort((a,b)=>b.line.split("%").length-a.line.split("%").length).slice(0,8);
}

export function productShares(raw:unknown,evidence:Evidence[],lang:string):ProductShare[]{
  if(!Array.isArray(raw))return [];
  const candidates=shareCandidates(evidence),out:ProductShare[]=[];
  for(const item of raw){
    const match=candidates.find(c=>c.id===item?.id&&c.index===item?.index);
    if(!match||typeof item.label!=="string"||typeof item.examples!=="string")continue;
    const {label,examples}=item;
    if(!label.trim()||label.length>55||examples.length>110||/[％%<>…\n]|https?:|\.{3}/i.test(label+examples)||
      [label,examples].some(s=>s&&(lang==="zh")!==/\p{Script=Han}/u.test(s)))continue;
    if(out.some(r=>r.id!==match.id||r.label===label||r.index===match.index))continue;
    const {id,index,year,value,qualifier}=match;
    out.push({id,index,year,value,qualifier,label,examples});
  }
  return out.reduce((s,r)=>s+r.value,0)>100.5?[]:out;
}

// A disclosure must add a fact. Rewording, formatting and citation links
// alone do not justify another click.
export function addsDetail(title:string,detail?:string){
  if(!detail)return false;
  const clean=(s:string)=>s.toLowerCase().replace(/[^\p{L}\p{N}]/gu,"");
  const a=clean(title),b=clean(detail);
  if(b.length<7||a.includes(b)||b.includes(a)&&b.length-a.length<10)return false;
  // English prose reuses the same letter pairs everywhere, so compare its words.
  if(!/\p{Script=Han}/u.test(detail)){
    const words=(s:string)=>new Set(s.toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)??[]);
    const old=words(title),next=[...words(detail)];
    return next.length>0&&next.filter(w=>!old.has(w)).length/next.length>.48;
  }
  const grams=new Set(Array.from({length:b.length-1},(_,i)=>b.slice(i,i+2)));
  return [...grams].filter(g=>!a.includes(g)).length/grams.size>.48;
}

// Preserve explicit issuer-defined categories even when the editor omits
// a label. Match the definition immediately preceding this specific share.
export function definedMix(evidence:Evidence[],lang:string,translations:Record<string,string>={}){
  const zh=lang==="zh";
  const result=shareCandidates(evidence).flatMap(c=>{
    const before=c.line.slice(0,c.line.indexOf(c.match));
    const match=before.match(/\b(consumable|durable|recurring|subscription|hardware|software|service|maintenance|licensing)\s+(?:products?|goods|services?|sales|revenues?)\b(?:,\s*(?:which we (?:consider|define) to be|including|such as)\s+([^%]{3,125}?),)?\s*(?:which\s+)?(?:collectively\s+)?(?:represented|accounted for|comprised|contributed)\s*$/i);
    if(!match)return [];
    const names:Record<string,string>={consumable:"消耗品",durable:"耐用品",recurring:"经常性收入",subscription:"订阅",hardware:"硬件",software:"软件",service:"服务",maintenance:"维护",licensing:"授权"};
    const kind=match[1].toLowerCase();
    const label=zh?names[kind]:kind[0].toUpperCase()+kind.slice(1)+(["consumable","durable"].includes(kind)?" goods":"");
    const examples=match[2]?(zh?translations[match[2]]??"":match[2]):"";
    return [{...c,label,examples}];
  });
  const direct=productShares(result,evidence,lang);
  if(direct.length)return direct;
  for(const [i,e] of evidence.entries()){
    if(e.form!=="10-K")continue;
    // Ordered lists are only safe with an explicit "respectively", one
    // denominator and one source period. Never normalize a partial list.
    const m=e.line.match(/^In (20\d\d), (?:the )?(.{3,165}?) (?:revenues?|sales) (?:represented|accounted for|comprised) ((?:[\d.]+%(?:, | and |, and )?){2,8}) of (?:our )?(?:total )?((?:wafer |product |service |net )?(?:sales|revenues?)), respectively\./i);
    if(!m||+m[1]<+e.date.slice(0,4)-1||+m[1]>+e.date.slice(0,4))continue;
    const names=m[2].split(/, (?:and )?| and /i);
    const values=[...m[3].matchAll(/(\d+(?:\.\d+)?)%/g)].map(x=>Number(x[1]));
    if(names.length!==values.length||values.some(v=>v<=0)||values.reduce((a,b)=>a+b,0)>100.5)continue;
    const basis=zh?translations[m[4]]:m[4];
    const labels=names.map(name=>zh?translations[name]??(/^\d+-nanometer$/i.test(name)?name.split("-")[0]+" 纳米":undefined):name);
    if(!basis||labels.some(x=>!x))continue;
    return values.map((value,index):ProductShare=>({id:i+1,index,year:m[1],value,label:labels[index]!,basis,examples:"",qualifier:"exact"}));
  }
  return [];
}
