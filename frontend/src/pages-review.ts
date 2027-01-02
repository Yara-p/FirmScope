import {investorVoice} from "./pages-insights.ts";
import {annualReading} from "./pages-annual-reading.ts";
import {definedMix} from "./pages-mix.ts";
import type { Filings, Report } from "./pages-research";
import type { Evidence } from "./pages-evidence";

export const reviewKeys=["drivers","exposure","monitor","profit","cash","balance","business","strategy","quality","interim"] as const;
// Three financial notes explain a conclusion the browser draws from the statements.
// Every other section states its own conclusion first, then the reasoning.
export const noteKeys=["profit","cash","balance"] as const;
type NoteKey=typeof noteKeys[number];
export type PointKey=Exclude<typeof reviewKeys[number],NoteKey>;
export type Point={claim:string;why:string};
export type Review = {financial:string;overall:string} & Partial<Record<NoteKey,string>> & Partial<Record<PointKey,Point>>;
export type Translations = Record<string,string>;

export function reviewInput(data:Filings, evidence:Evidence[]) {
  const current=(form:"10-K"|"10-Q")=>{
    const n=data.narratives?.[form];
    return n?.accession&&n.accession===data.filings.find(f=>f.form===form)?.accession_number?n:undefined;
  };
  const annual=current("10-K"),quarter=current("10-Q");
  const research=annual?.context?.research;
  const supplemental={
    economics:research?.economics,initiatives:research?.strategy,
    annualDrivers:research?.drivers,
    segmentRows:annual?.groups?.slice(0,2).map(g=>({axis:g.axis,rows:g.rows.slice(0,8).map(r=>[r.name,r.revenue])})),
    exposures:annual?.riskDetails?Object.entries(annual.riskDetails).slice(0,6).map(([h,lines])=>[h,lines[0]]):undefined,
    ...(quarter?.context?.research?.drivers?.length?{interim:{filed:data.filings.find(f=>f.form==="10-Q")?.filing_date,drivers:quarter.context.research.drivers}}:{})
  };
  if(!("cards" in data)){
    if(!annual || data.filings.find(f=>f.form==="10-K")?.accession_number!==annual.accession)return;
    const passages=evidence.filter(e=>e.accession===annual.accession&&e.topic!=="risks" && /\b(?:premiums and pay claims|fee income is linked|sale[s]? of|sell|sold|revenue[s]? from|payment[s]?|subscrip\w*|services? to|fees?|we (?:offer|provide|market)|distribution of|segment (?:covering|includ\w*))\b/i.test(e.line)).slice(0,12).map(e=>e.line);
    if(!passages.length&&!annual.groups?.length)return;
    const group=annual.groups?.find(g=>g.axis==="product")??annual.groups?.[0];
    return {profileOnly:true,...supplemental,passages,linesOfBusiness:group?.rows.slice().sort((a,b)=>b.revenue-a.revenue).slice(0,4).map(r=>r.name)};
  }
  const report=data as Report;
  const year=report.latest_fiscal_year;
  if(!year)return;
  const metrics=["revenue","gross_profit","operating_income","net_income","operating_cash_flow","capex",
    "free_cash_flow","total_debt","cash_and_short_term_investments","net_debt","ebitda","interest_expense","research_and_development","dividends_paid","share_repurchases"];
  const history=report.financials?.rows.filter(r=>metrics.includes(r.metric_id)).flatMap(row=>{
    const values=row.cells.filter(c=>c.value!=null && c.fiscal_year!=null && c.fiscal_year<=year)
      .map(c=>[c.fiscal_year,c.value]);
    return values.length?[[row.metric_id,Object.fromEntries(values)]]:[];
  })??[];
  const ratios=report.cards.filter(c=>c.current.fiscal_year===year && c.current.value!=null &&
    ["revenue_yoy","operating_margin","net_margin","fcf_margin","roic","current_ratio","debt_to_assets","net_debt_to_ebitda","interest_coverage","ocf_to_net_income","inventory_yoy","accounts_receivable_yoy"].includes(c.metric_id))
    .map(c=>[c.metric_id,c.current.value]);
  if(!history.length&&!ratios.length)return;
  const discussion=!report.annualChanged && annual && report.filings.find(f=>f.form==="10-K")?.accession_number===annual.accession
    ?annual.context?.discussion??[]:[];
  const passages=report.annualChanged?[]:evidence.filter(e=>e.topic==="intro"||e.topic==="key_dependencies"||e.topic==="growth_focus").slice(0,5);
  return {year,...(!report.annualChanged?supplemental:{}),annualUSD:Object.fromEntries(history),currentRatios:Object.fromEntries(ratios),
    // The page prints these conclusions. The written reasoning has to explain them.
    conclusions:Object.fromEntries(Object.entries(annualReading(report,true)).filter(([,r])=>r.claim).map(([k,r])=>[k,r.claim])),
    flags:report.red_flags.filter(f=>f.status==="watch"||f.status==="alert").map(f=>[f.id,f.status]),
    passages,discussion,risks:report.annualChanged?[]:evidence.filter(e=>e.topic==="risks").map(e=>e.line).slice(0,4)};
}

function prose(value:unknown,lang:string,limit:number):value is string {
  return typeof value==="string" && value.trim().length>1 && value.length<=limit &&
    !/[<>\p{Cc}]|https?:|www\./iu.test(value) &&
    (lang==="zh"?/\p{Script=Han}/u.test(value)&&!/(?:[a-zA-Z]{2,} +){6}/.test(value):
      /[A-Za-z]/.test(value)&&!/[\p{Script=Han}]/u.test(value));
}

export function validateReview(value:unknown,lang:string,profileOnly=false):Review|undefined {
  const {financial,overall}=(value??{}) as Partial<Review>;
  function extend(review:Review){
    const seen=new Set<string>([review.financial,review.overall]);
    const usable=(part:unknown,limit:number):part is string=>prose(part,lang,limit)&&!/[\d%$￥％{}…]|\.{3}/u.test(part)&&!seen.has(part)&&!!seen.add(part);
    for(const key of reviewKeys){
      const part:unknown=(value as Review)[key];
      if((noteKeys as readonly string[]).includes(key)){
        if(usable(part,850))review[key as NoteKey]=investorVoice(part);
        continue;
      }
      const {claim,why}=(part??{}) as Partial<Point>;
      if(usable(claim,260)&&usable(why,850))review[key as PointKey]={claim:investorVoice(claim),why:investorVoice(why)};
    }
    return review;
  }
  if(profileOnly){
    if(!prose(overall,lang,500)||/[\d%$￥％{}…]|\.{3}/u.test(overall))return;
    // Claims and loss ratios measure underwriting performance. They cannot
    // serve as a proxy for the change in reported insurance revenue.
    const cleaned=overall.split(lang==="zh"?/(?<=[。！？；])\s*/u:/(?<=[.!?])\s+/u)
      .filter(line=>!(/赔付比|赔付率|loss ratio|claims ratio/i.test(line)&&/收入|营收|revenue/i.test(line)))
      .join(lang==="zh"?"":" ").replace(/；(?=[^；]*$)/u,"。").trim();
    if(cleaned.length>=12)return extend({financial:"",overall:investorVoice(cleaned)});
    return;
  }
  if(!prose(financial,lang,1000)||!prose(overall,lang,1000)||financial===overall)return;
  // Figures are displayed directly from the report, never copied from generated prose.
  if([financial,overall].some(s=>s.length<12 || /[\d%$￥％{}]/u.test(s)))return;
  return extend({financial:investorVoice(financial),overall:investorVoice(overall)});
}

// The Worker and browser reconstruct the same ordered batches independently.
// Translation keys are full source lines, never positions across filings.
export function translationBatches(data:Filings,known:Translations){
  const lines=new Set<string>();
  function add(line:string){
    if(line && !Object.hasOwn(known,line))lines.add(line);
  }
  const docs=(["10-K","10-Q"] as const).flatMap(form=>{
    const doc=data.narratives?.[form];
    return doc && data.filings.find(f=>f.form===form)?.accession_number===doc.accession?[doc]:[];
  });
  for(const doc of docs){
    for(const row of definedMix((doc.context?.shares??[]).map(line=>({line,date:data.filings.find(f=>f.accession_number===doc.accession)?.filing_date??"",form:"10-K",accession:doc.accession,topic:"sales"})),"en")){
      if(row.basis){add(row.basis);add(row.label);}
      add(row.examples);
    }
    for(const group of doc.groups??[])for(const item of group.rows)add(item.name);
    for(const line of doc.topics.risks??[])add(line);
  }
  for(const line of data.detail?.risks??[])add(line);
  for(const doc of docs)if(!doc.context?.research)for(const line of doc.context?.discussion??[])add(line);
  for(const doc of docs)if(!doc.context?.research)for(const line of Object.values(doc.riskDetails??{}).flat())add(line);
  const batches:string[][]=[];
  let size=0;
  for(const line of lines){
    if(!batches.length || size+line.length>3400 || batches.at(-1)!.length>=18){
      batches.push([]);
      size=0;
    }
    batches.at(-1)!.push(line);
    size+=line.length;
  }
  return batches;
}

export function validateTranslations(value:unknown,lines:string[]):Translations {
  const result:Translations=Object.create(null);
  if(!Array.isArray(value))return result;
  const months="January February March April May June July August September October November December".split(" ");
  const dated=(s:string)=>s.replace(/\b([A-Z][a-z]+) (?:(\d{1,2}), )?(\d{4})\b/g,
    (match,month,day,year)=>months.includes(month)?year+"年"+(months.indexOf(month)+1)+"月"+(day?Number(day)+"日":""):match);
  const figures=(s:string)=>(s.match(/\d+(?:[.,]\d+)*%?/g)??[]).sort().join("|");
  for(const row of value){
    if(!Number.isInteger(row?.id)||!prose(row.text,"zh",1500))continue;
    const line=lines[row.id-1];
    if(!line||/…|\.{3}/.test(row.text)||/[（(“]$/.test(row.text)||(figures(row.text)!==figures(line)&&figures(row.text)!==figures(dated(line))))continue;
    // Filings can call gross profit in dollars "gross margin". A change in
    // dollars is not a change in the gross margin percentage.
    let text=row.text;
    if(/^Gross margin (increased|decreased) (by )?\$/i.test(line))text=text.replace("毛利率","毛利润");
    if(/^Operating income\b/i.test(line))text=text.replace(/运营收入|营业收入|经营收入/,"营业利润");
    result[line]=text;
  }
  return result;
}
