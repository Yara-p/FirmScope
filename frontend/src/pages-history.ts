import {useEffect,useState} from "react";
import type {Report} from "./pages-research";
import {workerOrigin} from "./pages-worker-origin";

type YearClose={end:string;stamp:string;price:number};
type Prices={key:string;rows:YearClose[]};

export function useFiscalCloses(report:Report,ticker:string){
  const table=report.financials!;
  // A fiscal year can end on any day, including a weekend. Use the actual
  // statement date instead of assuming a December or calendar month end.
  const ends=table.years.map(year=>{
    for(const row of table.rows){
      const end=row.cells.find(c=>c.fiscal_year===year && c.period_end)?.period_end;
      if(end && /^\d{4}-\d\d-\d\d$/.test(end))return end;
    }
  });
  const symbol=ticker.replaceAll(".","-");
  const dates=ends.filter(Boolean).join(",");
  const key=symbol+"/"+dates;
  const [attempt,retry]=useState(0);
  const [state,save]=useState<Prices>();
  useEffect(()=>{
    const controller=new AbortController();
    async function load(){
      if(!workerOrigin || !dates || !/^[A-Z][A-Z0-9]{0,6}(-[AB])?$/.test(symbol))return [];
      const res=await fetch(workerOrigin+"/v2/history/"+key,{
        credentials:"omit",referrerPolicy:"no-referrer",redirect:"error",cache:attempt?"reload":"default",
        signal:AbortSignal.any([controller.signal,AbortSignal.timeout(16000)])
      });
      if(!res.ok)return [];
      const payload=await res.json();
      if(payload.symbol!==symbol||!Array.isArray(payload.rows))return [];
      return payload.rows.filter((row:YearClose)=>row && dates.split(",").includes(row.end) &&
        /^\d{4}-\d\d-\d\d$/.test(row.stamp) && row.stamp<=row.end && Date.parse(row.end)-Date.parse(row.stamp)<=6*86400000 &&
        Number.isFinite(row.price) && row.price>0);
    }
    void load().catch(()=>[]).then(rows=>{if(!controller.signal.aborted)save({key,rows});});
    return ()=>controller.abort();
  },[symbol,key,dates,attempt]);
  const ready=state?.key===key;
  return {loading:!ready,prices:ends.map(end=>ready?state.rows.find(r=>r.end===end):undefined),
    retry:()=>{save(undefined);retry(n=>n+1);}};
}
