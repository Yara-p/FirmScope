import {ExpandScope,Expandable} from "./components/research/Expand";
import {hint,panel,useLabels} from "./pages-common";
import type {Brief} from "./pages-business";
import type {Review,Translations} from "./pages-review";
import type {Report} from "./pages-research";
import MetricInfo from "./components/MetricInfo";

type Answer=Brief["strategy"][number];
function Disclosure({item}:{item:Answer}){
  if(!item.extra)return <span className="block leading-6">{item.text}</span>;
  return <Expandable head={()=><span className="leading-6">{item.text}</span>}
    body={<div className="my-2 space-y-1 border-l-2 border-line pl-3">
      <p>{item.extra}</p>
      {item.url?<a href={item.url} target="_blank" rel="noreferrer" className="text-xs text-good hover:underline">{item.label} ↗</a>:item.label}
    </div>}/>;
}

export function BusinessBrief({brief,loading,retry,strategy=false}:{
  brief:Brief;loading:boolean;retry:()=>void;strategy?:boolean
}){
  const t=useLabels();
  const missing=strategy?!brief.strategy.length:!brief.fields.length&&!brief.intro;
  if(missing)return <div role="status" className={panel+" "+hint}>
    {loading?t("Reading the filing and checking sources…","正在研读财报并核对出处…"):
      strategy?t("No verified initiatives available.","暂未取得有财报依据的战略举措。"):t("No verified profile is available.","暂未取得有财报依据的公司画像。")}
    {!loading&&<button type="button" className="ml-2 text-good" onClick={retry}>{t("Retry","重新生成")}</button>}
  </div>;
  const expandable=(strategy?brief.strategy:brief.fields.flatMap(([,items])=>items)).some(r=>r.extra);
  return <ExpandScope>{toggle=><div className={panel+" space-y-3 text-sm"}>
    <div className="flex items-start justify-between gap-3">
      {strategy?<h3 className="font-semibold">{t("Management priorities","管理层的行动重点")}</h3>:
        brief.intro?<div className="min-w-0 text-[15px] font-semibold"><Disclosure item={brief.intro}/></div>:
          <h3 className="font-semibold">{t("Company overview","经营概况")}</h3>}
      {expandable&&<span className="shrink-0 pt-0.5">{toggle}</span>}
    </div>
    {strategy?<ol className="divide-y divide-line">
      {brief.strategy.map((item,i)=><li key={item.original} className="flex items-start gap-3 py-3">
        <span className="num rounded-md bg-good-soft px-2 py-1 text-xs font-semibold text-good">0{i+1}</span>
        <div className="min-w-0 flex-1"><Disclosure item={item}/></div>
      </li>)}
    </ol>:<dl className="divide-y divide-line">
      {brief.fields.map(([heading,items])=><div key={heading} className="grid items-start gap-1.5 py-3 sm:grid-cols-[8rem_minmax(0,1fr)]">
        <dt className="pt-0.5 text-xs font-semibold leading-5 text-muted">{heading}</dt>
        <dd className="min-w-0 space-y-1">
          {items.map(item=><div key={item.original+item.text} className="flex gap-2">{!item.extra&&<span aria-hidden="true" className="leading-6 text-good">•</span>}<Disclosure item={item}/></div>)}
        </dd>
      </div>)}
    </dl>}
  </div>}</ExpandScope>;
}

// Keep reported changes outside the language model, including their units,
// denominators and fiscal periods. An absent year never defaults to zero.
export function annualSignals(report:Report){
  const year=report.latest_fiscal_year;
  if(!year)return [];
  function value(id:string,fy:number){
    return report.financials?.rows.find(r=>r.metric_id===id)?.cells.find(c=>c.fiscal_year===fy)?.value??NaN;
  }
  return [["revenue","revenue_yoy"],["operating_income","operating_margin"],["net_income","net_margin"],["free_cash_flow","fcf_margin"]].flatMap(([metric,id])=>{
    const measure=(fy:number)=>{
      const n=value(metric,fy),sales=value("revenue",fy);
      return id==="revenue_yoy"?n:sales>0?n/sales:NaN;
    };
    const n=measure(year),prior=measure(year-1);
    const delta=id==="revenue_yoy"?(prior>0?n/prior-1:NaN):n-prior;
    return Number.isFinite(delta)?[{id,delta:delta*100}]:[];
  });
}

export function Assessment({report,review,brief,translations,url,loading,retry}:{
  report:Report;review?:Review;brief?:Brief;translations?:Translations;url:string;loading:boolean;retry:()=>void
}){
  const t=useLabels(),fy=report.latest_fiscal_year;
  const names:Record<string,string>={revenue_yoy:t("Revenue growth","营收同比"),operating_margin:t("Operating margin","营业利润率"),
    net_margin:t("Net margin","净利率"),fcf_margin:t("FCF margin","自由现金流率")};
  const signals=annualSignals(report);
  const sections=[
    [t("What drove the results","业绩驱动"),review?.drivers],
    [t("Downside scenario","下行情景"),review?.exposure],
    [t("What would change the assessment","下期验证"),review?.monitor]
  ];
  const discussion=brief?.discussion??[];
  return <div className={panel+" space-y-4"}>
    {review?<p className="text-[15px] font-semibold leading-7">{review.overall}</p>:
      <p role="status" className={hint}>{loading?t("Assessing the results…","正在分析经营表现…"):t("Assessment unavailable.","综合分析暂不可用。")}
      {!loading&&<button className="ml-2 text-good" onClick={retry}>{t("Retry","重试")}</button>}</p>}
    {!!signals.length&&fy&&<div className="space-y-2">
      <p className={hint}>FY{fy} {t("vs.","较")} FY{fy-1} · {t("Change","变动")}</p>
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        {signals.map(({id,delta})=><div key={id} className="rounded-lg bg-page p-3">
          <div className="flex items-start justify-between gap-1 text-xs text-muted">{names[id]}<MetricInfo label={names[id]} id={id}/></div>
          <b className={"num text-lg "+(delta>0?"text-up":delta<0?"text-down":"")}>{delta>0?"+":""}{delta.toFixed(2)}
            <span className="text-xs">{id==="revenue_yoy"?"%":t(" pp"," 个百分点")}</span></b>
        </div>)}
      </div>
    </div>}
    {sections.map(([label,text])=>text&&<div key={label} className="grid items-start gap-1 sm:grid-cols-[8rem_minmax(0,1fr)]">
      <h4 className="text-xs font-semibold leading-7 text-muted">{label}</h4>
      <p className="text-sm leading-7">{text}</p>
    </div>)}
    {!!discussion.length&&<details className="border-t border-line pt-3 text-xs text-muted">
      <summary className="cursor-pointer text-good">{t("Management discussion · filing excerpts","查阅管理层讨论依据")} · 10-K</summary>
      <ul className="mt-2 list-disc space-y-2 pl-4 text-[13px] leading-6">{discussion.map(line=>
        <li key={line}>{t(line,translations?.[line]??"查看年报原文")} <a href={url+"#:~:text="+encodeURIComponent(line)} target="_blank" rel="noreferrer" className="text-good">10-K ↗</a></li>)}</ul>
    </details>}
  </div>;
}
