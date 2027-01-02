import {riskBatches,validateRiskNotes,type RiskNotes} from "./pages-insights";
import { productShares } from "./pages-mix";
import { useEffect, useState } from "react";
import type { Filings } from "./pages-research";
import { enrichRows, fingerprint, selectEvidence, validatedRows, withFilings, type Summary } from "./pages-evidence";
import { reviewInput, translationBatches, validateReview, validateTranslations, type Review, type Translations } from "./pages-review";

import { workerOrigin as endpoint } from "./pages-worker-origin";
type State = { data:Filings; lang:string; summary?:Summary; review?:Review; translations?:Translations;
  riskNotes?:RiskNotes;readingRisks?:boolean;detailing?:boolean;profiling:boolean; reviewing:boolean; translating:boolean; incomplete?:boolean };
// Switching tabs or languages should not discard an already translated report.
const cache=new WeakMap<Filings,Map<string,State>>();

export function useLatestFilings(cik:string,base?:Filings,enabled=true){
  const [state,set]=useState<{cik:string;data?:Filings}>();
  const [version,retry]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    async function load(){
      if(!enabled||!endpoint||!navigator.onLine)return base;
      const res=await fetch(endpoint+"/v3/"+cik+"/filings",{credentials:"omit",cache:"no-store",
        signal:AbortSignal.any([controller.signal,AbortSignal.timeout(35000)])});
      if(!res.ok)return base;
      const update=await res.json();
      return update.cik===cik&&Array.isArray(update.filings)?withFilings(base,update):base;
    }
    load().catch(()=>base).then(data=>{if(!controller.signal.aborted)set({cik,data})});
    return ()=>controller.abort();
  },[cik,base,version,enabled]);
  return {data:state?.cik===cik?state.data:undefined,checking:state?.cik!==cik,retry:()=>{set(undefined);retry(i=>i+1)}};
}

export function useReportAnalysis(cik:string, data:Filings|undefined, language:string) {
  const lang = language==="en" ? "en" : "zh";
  const [state,setState] = useState<State>();
  const [attempt,retry]=useState(0);
  useEffect(()=>{
    if(!data)return;
    const controller=new AbortController();
    const saved=cache.get(data)??new Map<string,State>();
    cache.set(data,saved);
    const previous=saved.get(lang);
    let draft:State={...previous,data,lang,profiling:!previous?.summary||attempt>0,reviewing:!previous?.review,translating:lang==="zh",incomplete:false};
    function publish(change:Partial<State>){
      if(controller.signal.aborted)return;
      draft={...draft,...change};
      saved.set(lang,draft);
      setState(draft);
    }
    const online=!!endpoint && navigator.onLine;
    function pause(ms:number){
      return new Promise<void>(resolve=>{
        const done=()=>{clearTimeout(timer);controller.signal.removeEventListener("abort",done);resolve()};
        const timer=setTimeout(done,ms);
        controller.signal.addEventListener("abort",done,{once:true});
      });
    }
    async function read(input:unknown,task?:string,retryLimit=true):Promise<{risks?:unknown;rows?:unknown;mix?:unknown;review?:unknown;partial?:boolean}|undefined>{
      if(!online || controller.signal.aborted)return;
      const hash=await fingerprint(input);
      const path=task?["v2",cik,lang,hash,task]:["v1",cik,lang,hash];
      // The Worker versions its prompts independently of a filing's content hash.
      // Revalidate with that shared cache when reopening a report.
      const response=await fetch([endpoint,...path].join("/"),{cache:"no-store",
        signal:AbortSignal.any([controller.signal,AbortSignal.timeout(90000)]),
        credentials:"omit",referrerPolicy:"no-referrer",redirect:"error"
      });
      if(response.status===429 && retryLimit && !controller.signal.aborted){
        await pause(61000);
        return read(input,task,false);
      }
      if(!response.ok)return;
      const payload=await response.json();
      if(payload.cik===cik && payload.hash===hash && payload.lang===lang)return payload;
    }
    const evidence=selectEvidence(data);
    const input=reviewInput(data,evidence);
    if(input && !previous?.review)void read(input,"review").then(payload=>publish({review:validateReview(payload?.review,lang,"profileOnly" in input)}))
      .catch(()=>{}).finally(()=>publish({reviewing:false}));
    else publish({reviewing:false});
    const profileJob=evidence.length && (!previous?.summary||attempt>0)?read(evidence).then(payload=>{
      const rows=validatedRows(payload?.rows,evidence,lang);
      if(rows.length)publish({summary:{rows,evidence,mix:productShares(payload?.mix,evidence,lang)}});
    }).catch(()=>{}).finally(()=>publish({profiling:false})):publish({profiling:false});
    async function addDetails(){
      await profileJob;
      const summary=draft.summary;
      if(!summary?.rows.length||controller.signal.aborted||summary.rows.some(r=>r.extraId)&&!attempt)return;
      publish({detailing:true});
      try{
        const result=await read(evidence,"details");
        if(result?.rows)publish({summary:{...summary,rows:enrichRows(summary.rows,result.rows,evidence,lang)}});
      }catch{/* A slow expansion must never hide the validated overview. */}
      finally{publish({detailing:false});}
    }
    async function readRisks(){
      const batches=riskBatches(data!);
      if(!batches.length)return;
      publish({readingRisks:true});
      const incomplete:number[]=[];
      for(const [i,batch] of batches.entries()){
        if(controller.signal.aborted)return;
        if(batch.every(r=>draft.riskNotes?.[r.heading]))continue;
        const result=await read(batch,"risks-"+i).catch(()=>undefined);
        if(result?.partial)incomplete.push(i);
        if(result?.risks)publish({riskNotes:{...draft.riskNotes,...validateRiskNotes(result.risks,batch,lang)}});
      }
      if(incomplete.length&&!controller.signal.aborted)await pause(15500);
      for(const i of incomplete){
        if(controller.signal.aborted)return;
        const result=await read(batches[i],"risks-"+i).catch(()=>undefined);
        if(result?.risks)publish({riskNotes:{...draft.riskNotes,...validateRiskNotes(result.risks,batches[i],lang)}});
      }
      publish({readingRisks:false});
    }
    if(online){void addDetails();void readRisks();}
    async function translate(report:Filings){
      const {known}=await import("./pages-translations");
      let translations=previous?.translations??known;
      publish({translations});
      // Reserve generation capacity for the profile before requesting batches.
      await profileJob;
      if(controller.signal.aborted)return;
      const batches=translationBatches(report,known);
      async function load(i:number){
        const lines=batches[i];
        if(controller.signal.aborted || lines.every(line=>Object.hasOwn(translations,line)))return;
        const payload=await read(lines,"lines-"+i).catch(()=>undefined);
        const result=validateTranslations(payload?.rows,lines);
        translations={...translations,...result};
        publish({translations});
        return payload?.partial;
      }
      const partial:number[]=[];
      for(const i of batches.keys())if(await load(i))partial.push(i);
      if(partial.length && !controller.signal.aborted){
        await pause(15500);
        for(const i of partial)await load(i);
      }
      const visible=new Set([
        ...report.detail?.risks??[],...report.narratives?.["10-K"]?.topics.risks??[],
        ...report.narratives?.["10-K"]?.groups?.flatMap(g=>g.rows.map(r=>r.name))??[]
      ]);
      const incomplete=batches.some(lines=>lines.some(line=>visible.has(line)&&!Object.hasOwn(translations,line)));
      publish({translating:false,incomplete});
    }
    if(lang==="zh")void translate(data).catch(()=>publish({translating:false,incomplete:true}));
    return ()=>controller.abort();
  },[cik,data,lang,attempt]);
  const current=state && state.data===data && state.lang===lang?state:data&&cache.get(data)?.get(lang);
  return {...current,profiling:current?.profiling??!!data,reviewing:current?.reviewing??!!data,translating:current?.translating??(!!data && lang==="zh"),
    retry:()=>retry(n=>n+1)};
}

// Reuse the filing assessment in Valuation. User-edited assumptions stay local.
export function useInvestmentReview(cik:string,data:Filings|undefined,lang:string){
  const [state,save]=useState<{data:Filings;lang:string;review?:Review}>();
  useEffect(()=>{
    if(!data||!endpoint||!navigator.onLine)return;
    const controller=new AbortController();
    const current=data;
    async function load(){
      const input=reviewInput(current,selectEvidence(current));
      if(!input)return;
      const hash=await fingerprint(input);
      const res=await fetch([endpoint,"v2",cik,lang,hash,"review"].join("/"),{cache:"no-store",
        signal:AbortSignal.any([controller.signal,AbortSignal.timeout(90000)]),credentials:"omit",redirect:"error",referrerPolicy:"no-referrer"});
      if(!res.ok)return;
      const payload=await res.json();
      if(!controller.signal.aborted&&payload.cik===cik&&payload.lang===lang&&payload.hash===hash)
        save({data:current,lang,review:validateReview(payload.review,lang,"profileOnly" in input)});
    }
    void load().catch(()=>undefined);
    return ()=>controller.abort();
  },[cik,data,lang]);
  return state&&state.data===data&&state.lang===lang?state.review:undefined;
}
