import {useEffect, useState} from "react";
import {field, hint, useLabels} from "./pages-common";
import {recentQuote, refreshAfter, sessionLabel, stocklakeQuote, type LastPrice} from "./pages-session";

type Status="loading"|"ready"|"offline"|"limit"|"unavailable";
type Snapshot={quote?:LastPrice;checked:number;status:Status};
const memory=new Map<string,Snapshot>();
let guestLimitUntil=0;

// Each browser is its own guest research client. No shared API key, quote proxy,
// public quote database, or third-party script with access to browser storage.
async function latest(symbol:string,token:string,signal:AbortSignal):Promise<LastPrice|undefined>{
  const options={signal:AbortSignal.any([signal,AbortSignal.timeout(12000)]),
    cache:"no-store",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer"} as const;
  if(token){
    const url=new URL("https://finnhub.io/api/v1/quote");
    url.searchParams.set("symbol",symbol);
    url.searchParams.set("token",token);
    const response=await fetch(url,options);
    if(!response.ok)return;
    const q=recentQuote(await response.json());
    if(q)return {...q,provider:"Finnhub",dateOnly:false};
    return;
  }
  if(Date.now()<guestLimitUntil)return;
  const response=await fetch("https://api.stocklake.dev/mcp",{
    ...options,method:"POST",headers:{"Accept":"application/json, text/event-stream","Content-Type":"application/json"},
    body:JSON.stringify({jsonrpc:"2.0",id:1,method:"tools/call",params:{name:"get_stock",arguments:{symbol}}})
  });
  if(response.status===401||response.status===429){
    const inSeconds=Number(response.headers.get("retry-after"));
    guestLimitUntil=inSeconds>0?Date.now()+inSeconds*1000:Math.ceil(Date.now()/86400000)*86400000;
    return;
  }
  if(!response.ok)return;
  const payload=await response.json();
  if(payload.id!==1 || payload.result?.isError || !payload.result?.content?.[0]?.text)return;
  return stocklakeQuote(JSON.parse(payload.result.content[0].text),symbol);
}

export function useQuote(ticker:string,exchange:string|undefined,token:string,connect:(key:string)=>void){
  const symbol=ticker.replaceAll("-",".");
  const valid=!!exchange && /^[A-Z][A-Z0-9]{0,6}(\.[AB])?$/.test(symbol);
  const key=(token?"personal:":"guest:")+symbol;
  const [snapshot,setSnapshot]=useState<Snapshot>(()=>memory.get(key)??{checked:0,status:"loading"});
  const [tries,retry]=useState(0);

  useEffect(()=>{
    const controller=new AbortController();
    let running=false;
    if(!valid){setSnapshot({checked:0,status:"unavailable"});return;}
    async function update(force=false){
      if(document.hidden||running||controller.signal.aborted)return;
      const last=memory.get(key),now=Date.now();
      const ttl=token?60_000:last?.status==="ready"?refreshAfter(now):15*60_000;
      if(last && !force && now-last.checked<ttl){setSnapshot(last);return;}
      running=true;
      let quote:LastPrice|undefined;
      try{quote=await latest(symbol,token,controller.signal);}catch{/* retain only a dated last observation */}
      running=false;
      if(controller.signal.aborted)return;
      const status:Status=quote?"ready":!navigator.onLine?"offline":!token&&guestLimitUntil>Date.now()?"limit":"unavailable";
      // A late response must never roll the header back to an older observation.
      const previous=last?.quote;
      const keep=previous && (!quote || quote.stamp.slice(0,10)<previous.stamp.slice(0,10)
        || (quote.stamp.slice(0,10)===previous.stamp.slice(0,10) && quote.timestamp<previous.timestamp));
      const next={checked:Date.now(),status,quote:keep?previous:quote};
      memory.set(key,next);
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
  },[symbol,key,token,valid,tries]);

  const quote=snapshot.quote;
  const status=snapshot.status;
  const session=quote?sessionLabel(quote):undefined;
  const price=quote?.price??"";
  return {symbol,valid,quote,status,session,price,connected:!!token,
    connect:(next:string)=>{setSnapshot({checked:0,status:"loading"});retry(0);memory.delete("personal:"+symbol);connect(next);},
    refresh:()=>retry(i=>i+1)};
}
export type QuoteState=ReturnType<typeof useQuote>;

function useQuoteLabel(state:QuoteState){
  const t=useLabels();
  if(state.status==="loading")return t("Checking…","查询中…");
  if(state.status==="limit")return t("Daily limit","今日限额已用完");
  if(state.status==="offline")return t("Offline","离线");
  if(state.status==="unavailable")return state.quote?t("Last saved","上次获取"):t("Unavailable","暂无报价");
  switch(state.session){
    case "previous":return t("Prior session","上一交易日");
    case "close":return t("Close","收盘");
    case "after":return t("After hours","盘后");
    case "pre":return t("Pre-market","盘前");
    default:return t("Last","最新");
  }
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
      {q?<>{q.stamp.slice(5)}{state.status!=="ready"&&" · !"}</>:label}
    </span>
  </button>;
}

export function QuoteField({state}:{state:QuoteState}){
  const t=useLabels(),label=useQuoteLabel(state);
  const {valid,quote,connected}=state;
  return <div className={"flex flex-wrap items-center gap-x-3 gap-y-1 "+hint}>
    <div className="flex flex-wrap items-baseline gap-x-2">
      <span>{t("Share price","每股价格")}</span>
      <strong className="num text-lg text-ink">{quote?quoteDollars(quote):"—"}</strong>
      <span>{label}{quote && " · "+quote.stamp}</span>
      <button type="button" className="text-good" onClick={state.refresh}>{t("Refresh","刷新")} ↻</button>
    </div>
    {quote && <a target="_blank" rel="noreferrer" className="text-good" href={connected?"https://finnhub.io/":"https://api.stocklake.dev/docs/tools"}>{quote.provider} ↗</a>}
    {(valid||connected) && <details className="basis-full">
      <summary className="cursor-pointer text-good">{t("Optional · Use personal Finnhub feed","可选 · 使用个人 Finnhub 行情")}</summary>
      {connected?<button className="text-good" onClick={()=>state.connect("")}>{t("Disconnect Finnhub","断开 Finnhub")}</button>
        :<form className="max-w-md" onSubmit={e=>{
          e.preventDefault();
          const key=String(new FormData(e.currentTarget).get("access")??"").trim();
          if(key){state.connect(key);e.currentTarget.reset();}
        }}>
          <a className="text-good" href="https://finnhub.io/register" target="_blank" rel="noreferrer">{t("Get a personal API key","申请个人 API 密钥")} ↗</a>
          <p>{t("Sent directly to Finnhub. Held in this tab until reload. Refreshes every minute while the page is visible.","仅直接发送至 Finnhub，刷新网页即清除。页面可见时每分钟更新。")}</p>
          <input className={field} name="access" required type="password" autoComplete="off" aria-label="Finnhub API key"/>
          <button className="text-good">{t("Connect","连接")}</button>
        </form>}
    </details>}
  </div>;
}
