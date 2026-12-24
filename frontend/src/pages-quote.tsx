import {useEffect, useState} from "react";
import {field, hint, useLabels} from "./pages-common";
import {recentQuote} from "./pages-session";

export function useQuote(ticker:string,exchange:string|undefined,enabled:boolean,token:string,connect:(key:string)=>void){
  const [manual,edit]=useState<string>();
  const [quote,setQuote]=useState<ReturnType<typeof recentQuote>>();
  const [failed,fail]=useState(false);
  const symbol=ticker.replaceAll("-",".");
  const venue=exchange==="Nasdaq"?"NASDAQ":exchange==="NYSE"?"NYSE":exchange==="NYSE American"?"AMEX":"";
  const valid=/^[A-Z][A-Z0-9]{0,6}(\.[AB])?$/.test(symbol)&&!!venue;
  useEffect(()=>{
    if(!valid||!token||!enabled){setQuote(undefined);return;}
    let running=false,active=true;
    const controller=new AbortController();
    async function update(){
      if(document.hidden||running)return;
      running=true;
      try{
        const url=new URL("https://finnhub.io/api/v1/quote");
        url.searchParams.set("symbol",symbol);
        url.searchParams.set("token",token);
        const response=await fetch(url,{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)]),
          cache:"no-store",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer"});
        if(!response.ok)throw Error();
        const q=recentQuote(await response.json());
        if(!q)throw Error();
        if(active){setQuote(q);fail(false);}
      }catch{if(active){setQuote(undefined);fail(true);}}
      finally{running=false;}
    }
    void update();
    const id=window.setInterval(update,60000);
    document.addEventListener("visibilitychange",update);
    window.addEventListener("online",update);
    return ()=>{active=false;controller.abort();window.clearInterval(id);
      document.removeEventListener("visibilitychange",update);window.removeEventListener("online",update);};
  },[symbol,token,valid,enabled]);
  return {symbol,venue,valid,quote,failed,connected:!!token,connect,manual,edit,price:manual??quote?.price??""};
}
export type QuoteState=ReturnType<typeof useQuote>;

export function QuoteField({state}:{state:QuoteState}){
  const t=useLabels();
  const {valid,symbol,manual,edit,price,quote,connected}=state;
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    if(quote||!valid)return;
    const update=()=>{if(!document.hidden)setRefresh(x=>x+1);};
    const timer=window.setInterval(update,120000);
    document.addEventListener("visibilitychange",update);
    window.addEventListener("online",update);
    return ()=>{window.clearInterval(timer);document.removeEventListener("visibilitychange",update);window.removeEventListener("online",update);};
  },[quote,valid]);
  const url="https://www.quotelinks.com/stocks/"+symbol.toLowerCase()+".html";
  // Isolate the official card from private notes and the personal key. Preserve both attribution links.
  const widget=valid?'<!doctype html><html><head><base target="_blank"><meta name="referrer" content="no-referrer"><style>body{margin:0;font:13px sans-serif}</style></head><body>'+
    '<div class="ql-stockcard" data-symbol="'+symbol+'" data-size="compact">'+
    '<a href="'+url+'">'+symbol+' stock quote</a> by <a href="https://www.quotelinks.com/">Quotelinks</a></div>'+
    '<script src="https://www.quotelinks.com/widgets/stockcard.js" async></script></body></html>':"";
  return <div className={"flex flex-wrap items-center gap-x-4 gap-y-1 "+hint}>
    <div className="min-w-0 w-48">
      <label>{t("Share price ($)","每股价格 ($)")}
        <input type="number" min="0" step="any" className={field+" num"} value={price}
          placeholder={t("Enter quote","输入报价")} onChange={e=>edit(e.target.value)}/>
      </label>
      {manual!==undefined?<button className="text-good" onClick={()=>edit(undefined)}>{t("Manual · Reset","手动输入 · 重置")}</button>
        :quote?<div>Finnhub · {quote.stamp}</div>
        :connected && valid?<div role="status">{state.failed?t("Fresh quote unavailable","无法获取最新报价"):t("Checking quote…","查询报价中…")}</div>:null}
    </div>
    {valid && !quote && <div className="min-w-0 w-full max-w-[300px]">
      <iframe key={refresh} title={symbol+" · Quotelinks"} className="block w-full rounded-lg bg-white border-0" height={178}
        sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox" referrerPolicy="no-referrer" srcDoc={widget}/>
      {t("Delayed quote. Enter the price to calculate.","延迟报价。请输入股价进行计算。")}
    </div>}
    {(valid||connected) && <details className="basis-full">
      <summary className="cursor-pointer text-good">{t("Automatic price input · Personal Finnhub key","自动填入价格 · 个人 Finnhub 密钥")}</summary>
      {connected?<button className="text-good" onClick={()=>state.connect("")}>{t("Disconnect Finnhub","断开 Finnhub")}</button>
        :<form className="max-w-md" onSubmit={e=>{
          e.preventDefault();
          const key=String(new FormData(e.currentTarget).get("access")??"").trim();
          if(key){state.connect(key);edit(undefined);e.currentTarget.reset();}
        }}>
          <a className="text-good" href="https://finnhub.io/register" target="_blank" rel="noreferrer">{t("Get a personal API key","申请个人 API 密钥")} ↗</a>
          <p>{t("Sent directly to Finnhub. Held in this tab until reload. Refreshes every minute while viewing valuation or credit.","仅直接发送至 Finnhub，刷新网页即清除。查看估值或信用时每分钟更新。")}</p>
          <input className={field} name="access" required type="password" autoComplete="off" aria-label="Finnhub API key"/>
          <button className="text-good">{t("Connect","连接")}</button>
        </form>}
    </details>}
  </div>;
}
