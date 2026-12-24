import { useEffect, useState } from "react";
import type { Filings } from "./pages-research";
import { fingerprint, selectEvidence, validatedRows, type Summary } from "./pages-evidence";

// Only a public Worker origin may go in the Pages bundle. Empty disables AI.
const endpoint:string = import.meta.env.VITE_FIRMSCOPE_AI_ORIGIN ?? "https://firmscope-overview.yara-p-apps.workers.dev";
type State = { data:Filings; lang:string; summary?:Summary };

export function useProfileSummary(cik:string, data:Filings|undefined, language:string) {
  const lang = language==="en" ? "en" : "zh";
  const [state,setState] = useState<State>();
  const enabled = !!data?.narratives && /^https:\/\/firmscope-overview\.[a-z0-9-]+\.workers\.dev$/.test(endpoint);
  useEffect(()=>{
    if(!enabled || !data)return;
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),45000);
    let active=true;
    async function read(report:Filings):Promise<Summary|undefined>{
      const evidence=selectEvidence(report);
      if(!evidence.length || !navigator.onLine)return;
      const hash=await fingerprint(evidence);
      const response=await fetch([endpoint,"v1",cik,lang,hash].join("/"),{
        signal:controller.signal,credentials:"omit",referrerPolicy:"no-referrer",redirect:"error"
      });
      if(!response.ok)return;
      const payload=await response.json();
      if(payload.cik!==cik || payload.hash!==hash || payload.lang!==lang)return;
      const rows=validatedRows(payload.rows,evidence,lang);
      if(rows.length)return {evidence,rows};
    }
    read(data).catch(()=>undefined).then(summary=>{
      clearTimeout(timeout);
      if(active)setState({data,lang,summary});
    });
    return ()=>{active=false;clearTimeout(timeout);controller.abort();};
  },[enabled,cik,data,lang]);
  if(!enabled)return {};
  if(state && state.data===data && state.lang===lang)return {summary:state.summary,status:state.summary?"ready":"fallback"};
  return {status:"loading"};
}
