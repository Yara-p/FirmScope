import MetricInfo from "./components/MetricInfo";
import {useEffect, useState} from "react";
import {hint, useLabels} from "./pages-common";
import {dailyClose, lastSession, recent, type LastPrice} from "./pages-session";

type Status="loading"|"ready"|"offline"|"limit"|"unavailable";
type Snapshot={quote?:LastPrice;checked:number;status:Status};
const memory=new Map<string,Snapshot>();
let guestLimitUntil=0;

// Each browser is its own guest research client. No shared API key, quote proxy,
// public quote database, or third-party script with access to browser storage.
async function latest(symbol:string,signal:AbortSignal):Promise<LastPrice|undefined>{
  const options={signal:AbortSignal.any([signal,AbortSignal.timeout(12000)]),
    cache:"no-store",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer"} as const;
  let close:LastPrice|undefined;
  try{
    const response=await fetch("https://getmarkethistory.com/api/v1/bars/stocks/us/"+symbol+"/1d?format=json",options);
    if(response.ok)close=dailyClose(await response.json(),symbol,"Market History");
  }catch{/* Try the other daily feed. */}
  if(signal.aborted || close?.stamp===lastSession(Date.now()) || Date.now()<guestLimitUntil)return close;
  try{
    const fallback={...options,signal:AbortSignal.any([signal,AbortSignal.timeout(5500)])};
    const response=await fetch("https://api.stocklake.dev/mcp",{
      ...fallback,method:"POST",headers:{"Accept":"application/json, text/event-stream","Content-Type":"application/json"},
      body:JSON.stringify({jsonrpc:"2.0",id:1,method:"tools/call",params:{name:"get_stock_history",arguments:{symbol,days:5}}})
    });
    if(response.status===401||response.status===429){
      const inSeconds=Number(response.headers.get("retry-after"));
      guestLimitUntil=inSeconds>0?Date.now()+inSeconds*1000:Math.ceil(Date.now()/86400000)*86400000;
      return close;
    }
    if(!response.ok)return close;
    const payload=await response.json();
    if(payload.id!==1 || payload.result?.isError || !payload.result?.content?.[0]?.text)return close;
    const other=dailyClose(JSON.parse(payload.result.content[0].text),symbol,"Stocklake");
    return other && (!close||other.stamp>close.stamp)?other:close;
  }catch{return close;}
}

function cached(key:string):Snapshot|undefined{
  const last=memory.get(key);
  if(last)return last;
  try{
    const item=JSON.parse(sessionStorage.getItem(key)??"null");
    if(item?.status==="ready" && item.checked<=Date.now() && recent(item.quote?.stamp) &&
       Number.isFinite(Number(item.quote.price)) && Number(item.quote.price)>0)return item;
  }catch{/* no browser cache */}
}

export function useQuote(ticker:string,exchange:string|undefined){
  const symbol=ticker.replaceAll("-",".");
  const valid=!!exchange && /^[A-Z][A-Z0-9]{0,6}(\.[AB])?$/.test(symbol);
  const key="firmscope.close."+symbol;
  const [snapshot,setSnapshot]=useState<Snapshot>(()=>cached(key)??{checked:0,status:"loading"});
  const [tries,retry]=useState(0);

  useEffect(()=>{
    const controller=new AbortController();
    let running=false;
    if(!valid){setSnapshot({checked:0,status:"unavailable"});return;}
    async function update(force=false){
      if(document.hidden||running||controller.signal.aborted)return;
      const last=cached(key),now=Date.now();
      if(last && !force && lastSession(now)===lastSession(last.checked) &&
         (last.quote?.stamp===lastSession(now)||now-last.checked<30*60_000)){
        setSnapshot(last);return;
      }
      running=true;
      let quote:LastPrice|undefined;
      try{quote=await latest(symbol,controller.signal);}catch{/* retain only a dated last observation */}
      running=false;
      if(controller.signal.aborted)return;
      const status:Status=quote?"ready":!navigator.onLine?"offline":guestLimitUntil>Date.now()?"limit":"unavailable";
      // A late response must never roll the header back to an older observation.
      const previous=last?.quote;
      const keep=previous && recent(previous.stamp) && (!quote||quote.stamp<previous.stamp);
      const next={checked:Date.now(),status,quote:keep?previous:quote};
      memory.set(key,next);
      if(next.quote)try{sessionStorage.setItem(key,JSON.stringify(next));}catch{/* private browsing */}
      setSnapshot(next);
    }
    void update(tries>0);
    const timer=window.setInterval(()=>void update(),30_000);
    const resume=()=>void update();
    const online=()=>void update(true);
    const offline=()=>setSnapshot(prev=>({...prev,status:"offline"}));
    document.addEventListener("visibilitychange",resume);
    window.addEventListener("online",online);
    window.addEventListener("offline",offline);
    return ()=>{controller.abort();window.clearInterval(timer);
      document.removeEventListener("visibilitychange",resume);
      window.removeEventListener("online",online);window.removeEventListener("offline",offline);};
  },[symbol,key,valid,tries]);

  const quote=snapshot.quote && recent(snapshot.quote.stamp)?snapshot.quote:undefined;
  const status=snapshot.status;
  const session=quote?.stamp===lastSession(Date.now())?"close":"previous";
  const price=quote?.price??"";
  return {symbol,valid,quote,status,session,price,
    refresh:()=>retry(i=>i+1)};
}
export type QuoteState=ReturnType<typeof useQuote>;

function useQuoteLabel(state:QuoteState){
  const t=useLabels();
  if(state.status==="loading")return t("Checking…","查询中…");
  if(state.status==="limit")return t("Daily limit","今日限额已用完");
  if(state.status==="offline")return t("Offline","离线");
  if(state.status==="unavailable")return state.quote?t("Last saved","上次获取"):t("Unavailable","暂无报价");
  return state.session==="close"?t("Close","收盘价"):t("Prior close","上次收盘价");
}

export function CompanyIcon({ticker}:{ticker:string}){
  const [missing,setMissing]=useState(false);
  return <span aria-hidden className="grid size-7 shrink-0 place-items-center overflow-hidden rounded-lg border border-line bg-white p-1 text-[11px] font-bold text-slate-700">
    {missing?ticker.slice(0,2):<img src={"https://logoapi.sh/ticker/"+encodeURIComponent(ticker)+".svg"} alt=""
      width="22" height="22" className="size-full object-contain" referrerPolicy="no-referrer" onError={()=>setMissing(true)}/>}
  </span>;
}

function quoteDollars(quote:LastPrice){
  const value=Number(quote.price);
  return value.toLocaleString("en-US",{style:"currency",currency:"USD",minimumFractionDigits:2,
    maximumFractionDigits:value<1?6:4});
}

export function QuoteBadge({state}:{state:QuoteState}){
  const t=useLabels(), label=useQuoteLabel(state),q=state.quote;
  const title=[state.symbol,label,q?.provider,q?.stamp,t("Refresh quote","刷新股价")].filter(Boolean).join(" · ");
  const price=q?quoteDollars(q):"—";
  return <button type="button" data-testid="header-quote" onClick={state.refresh} title={title}
    aria-label={state.symbol+" "+price+" · "+title}
    className="flex shrink-0 flex-col items-end whitespace-nowrap rounded-lg px-1 py-0.5 text-right tabular-nums hover:bg-neutral-soft">
    <span className="text-[15px] font-semibold leading-5 tracking-tight text-ink">{price}</span>
    <span className="text-[10px] leading-3 text-muted">
      {q?<>{(state.session==="close"?t("Close","收盘"):t("Prior","前收"))+" · "+q.stamp.slice(5)}{state.status!=="ready"&&" · !"}</>:label}
    </span>
  </button>;
}

export function QuoteField({state}:{state:QuoteState}){
  const t=useLabels(),label=useQuoteLabel(state);
  const {quote}=state;
  return <div className={"flex flex-wrap items-center gap-x-3 gap-y-1 "+hint}>
    <div className="flex flex-wrap items-baseline gap-x-2">
      <span>{t("Share price","每股价格")}<MetricInfo id="close" label={t("Share price","每股价格")}/></span>
      <strong className="num text-lg text-ink">{quote?quoteDollars(quote):"—"}</strong>
      <span>{label}{quote && " · "+quote.stamp}</span>
      <button type="button" className="text-good" onClick={state.refresh}>{t("Refresh","刷新")} ↻</button>
    </div>
    {quote && <a target="_blank" rel="noreferrer" className="text-good" href={quote.provider==="Market History"?"https://getmarkethistory.com/data/stocks/us/":"https://api.stocklake.dev/docs/tools"}>{quote.provider} ↗</a>}
  </div>;
}
