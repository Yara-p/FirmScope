import {Points} from "./pages-points";
import {strategyGuide} from "./strategy-guide";
import {useEffect,useState} from "react";
import {useLanguage} from "./i18n/language";
import {amount,fmt,hint,panel,useLabels} from "./pages-common";
import type {Report} from "./pages-research";
import {workerOrigin} from "./pages-worker-origin";
import {fingerprint} from "./pages-evidence";
import {assess,ids,tests,strategies,screen,screenFacts,screenText} from "./pages-screen";
import MetricInfo from "./components/MetricInfo";

function Synthesis({code,cik}:{code:string;cik:string}){
  const t=useLabels(),lang=useLanguage()==="en"?"en":"zh";
  const [attempt,retry]=useState(0);
  const [result,save]=useState<{key:string;text?:string}>();
  const key=[code,cik,lang,attempt].join("/");
  const view=assess(code,lang);
  useEffect(()=>{
    const controller=new AbortController();
    async function generate(){
      const facts=screenFacts(code,lang);
      if(!facts||!workerOrigin)return;
      const hash=await fingerprint(facts);
      const response=await fetch([workerOrigin,"v2",cik,lang,hash,"screen-"+code].join("/"),{
        signal:AbortSignal.any([controller.signal,AbortSignal.timeout(90000)]),
        credentials:"omit",redirect:"error",referrerPolicy:"no-referrer"});
      if(!response.ok)return;
      const data=await response.json();
      if(data.cik===cik && data.lang===lang && data.hash===hash)return screenText(data.analysis,lang);
    }
    const timer=setTimeout(()=>void generate().catch(()=>undefined).then(text=>{
      if(!controller.signal.aborted)save({key,text});
    }),850);
    return ()=>{clearTimeout(timer);controller.abort()};
  },[code,cik,lang,key]);
  return <div className={panel+" space-y-4"} aria-live="polite" data-testid="strategy-synthesis">
    <h3 className="font-semibold">{t("Cross-strategy assessment","多策略综合研判")}</h3>
    {view&&<p className="text-base font-bold leading-7">{view.conclusion}</p>}
    {view&&<Points rows={view.points}/>}
    <div className="border-t border-line pt-3">
      <h4 className="text-xs font-semibold leading-6 text-muted">{t("Going deeper","再深入一层")}</h4>
      <p className="text-sm leading-7">{result?.key!==key?t("Comparing the strategies…","正在对比各策略…"):
        result.text??t("The extra commentary is unavailable. The points above still apply.","补充解读暂不可用，不影响以上结论。")}</p>
      {result?.key===key&&!result.text&&<button className="text-xs text-good" onClick={()=>retry(n=>n+1)}>{t("Retry","重试")}</button>}
    </div>
  </div>;
}

export function Strategies({report,cik,price,cap,ev,onSignals}:{onSignals:(code:string)=>void;report:Report;cik:string;price:number;cap:number;ev:number}){
  const t=useLabels();
  const [limits,set]=useState(()=>ids.map(k=>String(tests[k][2])));
  const ratio=(id:string)=>report.cards.find(c=>c.metric_id===id)?.current.value??NaN;
  const cash=amount(report,"free_cash_flow"),div=amount(report,"dividends_paid");
  const multiple=(n:number,d:number)=>n>0&&d>0?n/d:NaN;
  const pe=multiple(price,amount(report,"eps_diluted"));
  const special:Record<string,number>={pe,pfcf:multiple(cap,cash),ev_ebitda:multiple(ev,amount(report,"ebitda")),
    peg:multiple(pe,ratio("eps_cagr_3y")*100),dividend_yield:cap>0?div/cap:NaN,dividend_cover:div>0?cash/div:NaN,
    fcf_yield:cap>0?cash/cap:NaN,payout_ratio:div>0?ratio("payout_ratio"):NaN};
  const checks=ids.map((id,i)=>{
    const [en,zh,,unit,higher]=tests[id];
    const value=(special[id]??ratio(id))*(unit==="%"?100:1);
    const status=screen(value,limits[i].trim()?Number(limits[i]):NaN,higher);
    return {id,label:t(en,zh),unit,higher,value,status,i};
  });
  function explainCheck(row:typeof checks[number]){
    const {value,higher,unit,label,status,i}=row;
    const target=Number(limits[i]);
    const test=(higher?"≥":"≤")+" "+(limits[i]||"—")+unit;
    if(status==="x")return "— "+label+" · "+test+" · "+t("No valid comparison","数据或门槛不足，无法比较");
    const delta=Math.abs(value-target);
    const distance=delta===0?t("At threshold","恰好达标"):
      (value>target?t("Above by ","高于门槛 "):t("Below by ","低于门槛 "))+
      (delta<0.005?"<0.01":fmt(delta))+(unit==="%"?t(" percentage points"," 个百分点"):t("×"," 倍"));
    return (status==="p"?"✓ ":"✗ ")+label+" "+fmt(value)+unit+" · "+t("Target ","门槛 ")+test+" · "+distance;
  }
  const code=checks.map(x=>x.status).join("");
  useEffect(()=>onSignals(code),[code,onSignals]);
  return <div className="space-y-3">
    <div className={"flex justify-between gap-3 "+hint}>
      <p>FY{report.latest_fiscal_year} · {t("Default limits are common starting points. Adjust them to the industry. ✓ passes, ✗ misses, — has no data.","默认门槛是常用的起点，可按行业调整。✓ 达标，✗ 未达标，— 缺数据。")}</p>
      <button className="shrink-0 text-good" onClick={()=>set(ids.map(k=>String(tests[k][2])))}>{t("Reset","恢复默认")}</button>
    </div>
    <div className="grid gap-3 lg:grid-cols-2">
      {strategies.map(([en,zh],i)=>{
        const rows=checks.slice(i*3,i*3+3);
        const guide=strategyGuide[rows[0].id];
        const count=rows.filter(x=>x.status!=="x").length;
        const n=rows.filter(x=>x.status==="p").length;
        const verdict=!count?t("Not enough data to judge.","数据不足，暂时无法判断。"):
          n===count?(count===3?t("Fits this strategy: ","符合这个策略：")+t(...guide.likes)+t(".","。"):t("Passes every check that has data.","有数据的指标都达标，但还缺一部分数据。")):
          n?t("Fits only in part. The weak spot is “","只符合一部分，短板在「")+rows.filter(x=>x.status==="f").map(x=>x.label).join(t(", ","、"))+t("”.","」。"):
          t("Does not fit: ","不符合这个策略：")+t(...guide.doubts)+t(".","。");
        return <article className="rounded-xl border border-line bg-card p-4" key={en}>
          <header className="mb-3 space-y-1.5">
            <div className="flex items-start gap-2"><h3 className="mr-auto text-sm font-semibold">{t(en,zh)}</h3>
              <span className="num text-xs text-muted">{count?n+" / "+count+" "+t("passed","达标"):"—"}</span>
              <MetricInfo label={t(en,zh)} lesson={<dl className="space-y-3">{([
                [t("The idea","核心思路"),guide.idea],[t("How the three checks work together","三个指标怎么配合"),guide.how],
                [t("The common mistake","最容易踩的坑"),guide.trap],[t("What to look up next","下一步查什么"),guide.next]
              ] as const).map(([title,copy])=><div key={title}><dt className="text-xs font-semibold text-good">{title}</dt><dd className="leading-6">{t(...copy)}</dd></div>)}
              </dl>}/></div>
            <p className="text-sm font-medium leading-6">{verdict}</p>
            <p className={hint}>{t(...guide.idea)}</p>
          </header>
          {rows.map(({id,i,label,unit,higher,status,value})=><div key={id} className="flex items-start gap-2 border-t border-line py-2 text-xs">
            <div className="mr-auto min-w-0 space-y-0.5"><span className="font-medium">{t(...guide.tests[id].asks)}</span>
              <span className="block text-muted">{label} <b className="num text-ink">{Number.isFinite(value)?fmt(value)+unit:"—"}</b></span>
              {status!=="x"&&<span className={"block "+(status==="p"?"text-up":"text-down")}>{t(...guide.tests[id][status==="p"?"pass":"miss"])}</span>}</div>
            <div className="flex items-center gap-1 self-center">{higher?"≥":"≤"}
              <input type="number" aria-label={label+t(" threshold","门槛")} step="any" className="num w-16 rounded border border-line bg-page p-1 text-sm"
                value={limits[i]} onChange={e=>set(limits.map((x,j)=>i===j?e.target.value:x))}/>{unit==="×"?t("x","倍"):unit}
              <b className={"w-5 text-center text-base "+(status==="p"?"text-up":status==="f"?"text-down":"text-muted")}>{status==="p"?"✓":status==="f"?"✗":"—"}</b>
            </div>
            <MetricInfo label={label} id={id} tip={explainCheck(checks[i])}/>
          </div>)}
        </article>;
      })}
    </div>
    {/[pf]/.test(code)&&<Synthesis code={code} cik={cik}/>}
  </div>;
}
