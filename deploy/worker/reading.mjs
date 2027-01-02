// Keep paragraphs intact until after resolving risk heading boundaries. Many
// 10-Ks repeat each heading in a bullet list before the actual discussion.
const clean=s=>s.replace(/^[•▪◦–—\s]+/,"").trim();
const key=s=>s.toLowerCase().replace(/[^a-z0-9]/g,"");
const useful=s=>s.length>=48&&s.length<980&&/[a-z]{4}/i.test(s)&&
  !/table of contents|forward.looking statements|incorporated by reference|refer to (?:item|note)|read in conjunction|the following table|(?:\d[\d,]*[\s.$()%-]+){5}/i.test(s);
const split=s=>s.split(/(?<!Inc\.|Corp\.|U\.S\.|e\.g\.)(?<=[.!?]) +(?=[A-Z])/).filter(useful);
const specificity=s=>Number(/\d|%/.test(s))+Number(/including|such as|for example|particularly|because |as a result|due to|primarily|depend|rely/i.test(s))+Number(/\b[A-Z][a-z]+\s+[A-Z][a-z]+|[A-Z]{3,}/.test(s));

export function riskSections(marked,preferred=[],fallback=[]){
  const lines=marked.map(s=>clean(s.replaceAll("§","")));
  const isTitle=marked.map((s,i)=>/^.{0,8}§/.test(s)&&lines[i].length>12&&lines[i].length<520);
  const candidates=new Map();
  const register=s=>{if(s&&s.length>25&&s.length<520&&!/registered public accounting|internal control over financial reporting|summary of|any of (these|the) risk|a number of risk|^below is/i.test(s))candidates.set(key(s),s)};
  const start=lines.findLastIndex(s=>/^item\s*1a\s*[.:-]?\s*risk factors\s*$/i.test(s));
  const end=start<0?-1:lines.findIndex((s,i)=>i>start&&/^item\s*(?:1b|1c|2)\b/i.test(s));
  for(let i=start;i>=0&&i<(end<0?lines.length:end);i++){
    if(isTitle[i]&&/may|could|would|exposed|dependent|subject to|failure|risk|disrupt|significant/i.test(lines[i]))register(lines[i]);
  }
  if(!candidates.size&&!preferred.length&&!fallback.length){
    for(const line of lines.slice(Math.max(start,0),end>0?end:undefined)){
      for(const sentence of split(line))if(/(?:may|could|might) (?:adversely|materially|negatively|result in|disrupt|affect|reduce|cause)/i.test(sentence))register(sentence);
      if(candidates.size>55)break;
    }
  }
  for(const h of [...fallback,...preferred])register(h);
  const result=new Map();
  const targets=[...candidates.entries()].sort((a,b)=>Number(preferred.includes(b[1]))-Number(preferred.includes(a[1])));
  for(const [i,s] of lines.entries()){
    if(s.length<26)continue;
    const norm=key(s),h=targets.find(([k])=>norm.includes(k))?.[1];
    if(!h)continue;
    const body=norm===key(h)?[]:split(s).filter(line=>!key(line).includes(key(h))&&!key(h).includes(key(line)));
    for(let j=i+1;j<Math.min(i+18,lines.length);j++){
      if(isTitle[j]||!isTitle[i]&&norm!==key(h)&&body.length>0||candidates.has(key(lines[j]))||/^item\s*\d|^[•▪]/i.test(marked[j]))break;
      body.push(...split(lines[j]));
      if(body.length>=18)break;
    }
    const selected=[...new Set(body)].map((text,index)=>({text,index,score:specificity(text)+(index===0?2:0)}))
      .sort((a,b)=>b.score-a.score).slice(0,5).sort((a,b)=>a.index-b.index).map(x=>x.text);
    if(selected.length>(result.get(h)?.length??0))result.set(h,selected);
  }
  const selected=preferred.slice();
  const available=[...result.keys()].filter(h=>!selected.includes(h));
  for(const re of [/demand|compet|customers?|sales/i,/suppl|manufactur|production/i,/debt|liquidity|interest rate/i,/tariff|regulat|law|polic/i,/security|technology|system/i,/launch|product|operation|business|depend/i]){
    if(selected.length>=6)break;
    const h=available.find(h=>!selected.includes(h)&&re.test(h));
    if(h)selected.push(h);
  }
  if(!preferred.length)for(const h of [...available,...fallback]){
    if(selected.length>=6)break;
    if(!selected.some(s=>key(s)===key(h))&&candidates.has(key(h)))selected.push(h);
  }
  return {headings:selected,details:Object.fromEntries(selected.filter(h=>result.has(h)).map(h=>[h,result.get(h)]))};
}

export function researchPassages(blocks,md,quarter){
  const all=blocks.flatMap(split);
  const change=/due to|offset by|attributable|primarily|reflecting|because|higher|lower|resulted from|driven|contribut|increase|decrease/i;
  const mdLines=md.filter(useful);
  const financial=[...new Set([...mdLines,...all])].filter(s=>change.test(s)&&!/(?:would|could|may|might|expect|assume|plan to)\b/i.test(s));
  const seen=new Set();
  function take(lines,re,n){
    const selected=lines.filter(s=>re.test(s)&&!seen.has(s)).map((s,i)=>({s,i,score:specificity(s)+Number(/\d/.test(s))*2+Number(/driven|primarily|because|due to|as a result|attributable|offset by/i.test(s))*2}))
      .sort((a,b)=>b.score-a.score||a.i-b.i).slice(0,n).map(({s})=>s);
    selected.forEach(s=>seen.add(s));
    return selected;
  }
  const drivers=[
    ...take(financial,/(?:net sales|revenues?).*(?:volume|pricing|price|mix|unit|growth|demand|currency|due to|driven|reflect)/i,quarter?2:4),
    ...take(financial,/operating (?:income|profit|expense)|gross (?:profit|margin)|cost of (?:sales|revenue)|selling.{0,15}administrative/i,quarter?1:3),
    ...take(financial,/operating activities|working capital|cash (?:provided|used)|cash flows? from operations/i,quarter?1:3),
    ...take(financial,/capital expenditures|repurchase|interest expense|borrowings|net income/i,quarter?1:3)
  ];
  if(quarter)return {drivers};
  const strategy=take(all,/(?:we (?:intend|plan|aim|seek|continue) to|our strategy (?:is|includes)|investing in|our strategic (?:objectives|priorities)|capital expenditures.*expect)/i,6);
  const economics=[
    ...take(all,/customer.{0,60}(?:accounted for|represent|purchase|renew|order)|(?:sell.through|reorder|subscription renewal|revenue is recognized when|pricing terms|seasonality)/i,4),
    ...take(all,/supplier.{0,60}(?:manufactur|source|depend)|distribution (?:network|center)|manufacturing facilit|licensing agreements?|third.party distributors?/i,3),
    ...take(all,/debt.{0,60}(?:covenant|matur)|(?:revolving credit|credit facility|debt agreements?).{0,80}(?:available|outstanding|matur|covenant)/i,2)
  ];
  return {drivers,strategy,economics};
}
