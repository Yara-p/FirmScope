import type { Filings } from "./pages-research";

export const topics = ["intro", "revenue_model", "products", "services", "customers", "risks",
  "channels", "moat", "growth_focus", "key_dependencies", "competition", "recognition",
  "sales", "earnings", "operations"] as const;
export type Topic = typeof topics[number];
export type Evidence = { form:"10-K"|"10-Q"; accession:string; date:string; topic:Topic; line:string };
export type AiRow = { topic:Topic; id:number; text:string };
export type Summary = { rows:AiRow[]; evidence:Evidence[] };

// Identical selection and ordering in the browser and the Worker. Limit the
// prompt by sampling across topics and forms before adding additional examples.
export function selectEvidence(report:Filings): Evidence[] {
  const evidence:Evidence[] = [];
  const seen = new Set<string>();
  let budget = 12500;
  for(let index=0;index<4;index++){
    for(const topic of topics){
      for(const form of ["10-K","10-Q"] as const){
        const doc = report.filings.find(f=>f.form===form);
        const item = report.narratives?.[form];
        if(!doc || !item || doc.accession_number!==item.accession || !doc.filing_date)continue;
        const line = item.topics[topic]?.[index]?.trim();
        if(!line || seen.has(line) || line.length>Math.min(900,budget))continue;
        seen.add(line);
        evidence.push({form,accession:item.accession,date:doc.filing_date,topic,line});
        budget-=line.length;
      }
    }
  }
  return evidence;
}

export async function fingerprint(evidence:Evidence[]){
  const bytes = new TextEncoder().encode(JSON.stringify(evidence));
  const hash = await crypto.subtle.digest("SHA-256",bytes);
  return Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,"0")).join("");
}

// Cite exactly one supplied passage per statement. Never use AI for numeric
// tables. Reject unsupported figures, free-form links, and malformed output.
export function validatedRows(input:unknown, evidence:Evidence[], lang:"en"|"zh"):AiRow[]{
  if(!Array.isArray(input))return [];
  const rows:AiRow[]=[];
  for(const row of input.slice(0,24)){
    if(!row || !Number.isInteger(row.id) || !topics.includes(row.topic) || typeof row.text!=="string")continue;
    const source=evidence[row.id-1];
    const text=row.text.trim();
    if(!source || text.length<3 || text.length>280 || /[<>\n\r]|https?:|www\.|\p{Cc}/u.test(text))continue;
    if((lang==="zh")!==/\p{Script=Han}/u.test(text))continue;
    const numbers=(s:string):string[]=>s.match(/\d+(?:[.,]\d+)*%?/g)??[];
    if(numbers(text).some(n=>!numbers(source.line).includes(n)))continue;
    if(["earnings","operations","sales"].includes(row.topic)&&source.form!=="10-Q")continue;
    if(rows.some(r=>r.text===text || (r.id===row.id && r.topic===row.topic)))continue;
    if(rows.filter(r=>r.topic===row.topic).length>=(row.topic==="intro"?1:3))continue;
    rows.push({id:row.id,topic:row.topic,text});
  }
  return rows;
}
