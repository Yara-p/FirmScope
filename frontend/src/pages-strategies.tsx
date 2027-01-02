import {lessons,reasons} from "./strategy-playbook";
import {strategyGuide} from "./strategy-guide";
import {useEffect,useState} from "react";
import {useLanguage} from "./i18n/language";
import {amount,fmt,hint,panel,useLabels} from "./pages-common";
import type {Report} from "./pages-research";
import {workerOrigin} from "./pages-worker-origin";
import {fingerprint} from "./pages-evidence";
import {comparison,ids,tests,strategies,screen,screenFacts,screenText} from "./pages-screen";
import MetricInfo from "./components/MetricInfo";

function Synthesis({code,cik}:{code:string;cik:string}){
  const t=useLabels(),lang=useLanguage()==="en"?"en":"zh";
  const [attempt,retry]=useState(0);
  const [result,save]=useState<{key:string;text?:string}>();
  const key=[code,cik,lang,attempt].join("/");
  const results=screenFacts(code,lang);
  const evidence=results?comparison(results,lang):[];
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
  return <div className={panel+" space-y-2"} aria-live="polite">
    <h3 className="font-semibold">{t("Cross-strategy assessment","多策略综合研判")}</h3>
    <ul className="space-y-1 text-xs leading-5">
      {evidence.map((line,i)=><li key={i} className="flex items-start gap-2"><span className="text-muted">•</span>{line}</li>)}
    </ul>
    <p className="text-sm leading-6">{result?.key!==key?t("Comparing the screens…","正在对比各策略…"):
      result.text??t("The assessment is unavailable. Review the tests above.","综合研判暂不可用，可先查看各项结果。")}</p>
    {result?.key===key&&!result.text&&<button className="text-xs text-good" onClick={()=>retry(n=>n+1)}>{t("Retry","重试")}</button>}
    <p className={hint}>{t("Only pass, fail or missing results are used for this assessment. Example screens do not predict returns.","综合研判仅依据各指标是否达标或缺数。示例筛选条件可调整，结果不代表未来收益。")}</p>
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
      <p>FY{report.latest_fiscal_year} · {t("Edit the thresholds. ✓ passes, ✗ misses and — is not assessed. Missing values are excluded.","可修改筛选门槛。✓ 达标，✗ 未达标，— 不适用或缺数据，不计入分母。")}</p>
      <button className="shrink-0 text-good" onClick={()=>set(ids.map(k=>String(tests[k][2])))}>{t("Reset","恢复默认")}</button>
    </div>
    <div className="grid gap-3 lg:grid-cols-2">
      {strategies.map(([en,zh,explain,cn],i)=>{
        const rows=checks.slice(i*3,i*3+3);
        const [approach,method,disagreement,conflict]=strategyGuide[rows[0].id];
        const lesson=lessons[rows[0].id];
        const count=rows.filter(x=>x.status!=="x").length;
        const n=rows.filter(x=>x.status==="p").length;
        return <article className="rounded-xl border border-line bg-card p-4" key={en}>
          <header className="mb-2 flex items-start gap-2"><h3 className="mr-auto text-sm font-semibold">{t(en,zh)}</h3>
            <span className="num text-xs text-muted">{count?n+" / "+count+" "+t("passed","达标"):"—"}</span>
            <MetricInfo label={t(en,zh)} description={t(explain,cn)} lesson={<>
              <section><h4 className="font-semibold">{t("Where this approach works","哪些公司适用")}</h4>{t(...lesson.fit)}</section>
              <section className="space-y-2">
                <h4 className="font-semibold">{t("Why these starting thresholds?","默认门槛怎么理解")}</h4>
                <p className={hint}>{t("These examples use the original settings. Your edited limits apply to the results above.","以下例子沿用初始门槛。上方的实际结果按你当前设置的门槛计算。")}</p>
                {rows.map(({id,label,unit,higher,status})=><div key={id} className="border-l-2 border-line pl-3">
                  <div className="font-medium">{label} {higher?"≥":"≤"} {tests[id][2]}{unit}
                    {status!=="p"&&<span className="ml-2 text-xs text-muted">{status==="x"?t("Check data first","需先核实数据"):t("Misses your limit","未达当前门槛")}</span>}</div>
                  <p>{t(...reasons[id])}</p></div>)}
              </section>
              <section className="rounded-lg bg-page p-3"><h4 className="font-semibold">{t("Stress test · hypothetical figures","情景演算 · 假设数据")}</h4>{t(...lesson.example)}</section>
              <section><h4 className="font-semibold">{t("What could change the conclusion?","查哪张表，什么情况需要重新判断")}</h4>{t(...lesson.review)}</section>
            </>} steps={t(approach,method)} conflict={t(disagreement,conflict)} checks={rows.map(explainCheck)}/></header>
          {rows.map(({id,i,label,unit,higher,status,value})=><div key={id} className="flex items-start gap-2 border-t border-line py-2 text-xs">
            <div className="mr-auto min-w-0"><span>{label}</span><b className="num mt-1 block">{Number.isFinite(value)?fmt(value)+unit:"—"}</b></div>
            <div className="flex items-center gap-1 self-center">{higher?"≥":"≤"}
              <input type="number" aria-label={label+t(" threshold","门槛")} step="any" className="num w-16 rounded border border-line bg-page p-1 text-sm"
                value={limits[i]} onChange={e=>set(limits.map((x,j)=>i===j?e.target.value:x))}/>{unit==="×"?t("x","倍"):unit}
              <b className={"w-5 text-center text-base "+(status==="p"?"text-up":status==="f"?"text-down":"text-muted")}>{status==="p"?"✓":status==="f"?"✗":"—"}</b>
            </div>
            <MetricInfo label={label} id={id} tip={t(en,zh)+" · "+explainCheck(checks[i])+" · "+t("Default rationale · ","默认门槛依据 · ")+t(...reasons[id])}/>
          </div>)}
        </article>;
      })}
    </div>
    {/[pf]/.test(code)&&<Synthesis code={code} cik={cik}/>}
  </div>;
}
