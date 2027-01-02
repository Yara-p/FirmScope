import {annualReading} from "./pages-annual-reading";
import {investorVoice} from "./pages-insights";
import {ExpandScope,Expandable} from "./components/research/Expand";
import {hint,panel,pct,useLabels} from "./pages-common";
import type {Brief} from "./pages-business";
import type {Review} from "./pages-review";
import type {Report} from "./pages-research";
import {Points,type PointRow} from "./pages-points";

type Answer=Brief["strategy"][number];
function Disclosure({item}:{item:Answer}){
  const t=useLabels();
  if(!item.extra)return <span className="block leading-6">{investorVoice(item.text)}</span>;
  return <Expandable head={()=><span className="leading-6">{investorVoice(item.text)}</span>}
    body={<div className="my-2 space-y-1 border-l-2 border-line pl-3">
      <p>{investorVoice(item.extra)}</p>
      {item.points?.map(([label,copy])=><p key={label} className="leading-6"><b className="mr-2 text-xs text-good">{label}</b>{copy}</p>)}
      {item.implication&&<p className="text-sm leading-6"><b className="mr-2 text-xs text-muted">{t("Investor check","投资观察")}</b>{investorVoice(item.implication)}</p>}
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
        <span className="num rounded-md bg-good-soft px-2 py-1 text-xs font-semibold text-good">{i+1}</span>
        <div className="min-w-0 flex-1"><Disclosure item={item}/></div>
      </li>)}
    </ol>:<dl className="divide-y divide-line">
      {brief.fields.map(([heading,items])=><div key={heading} className="grid items-start gap-1.5 py-3 sm:grid-cols-[8rem_minmax(0,1fr)]">
        <dt className="pt-0.5 text-xs font-semibold leading-5 text-muted">{heading}</dt>
        <dd className="min-w-0"><ol className="space-y-1">
          {items.map((item,i)=><li key={item.original+item.text} className="flex gap-2"><span className="num w-4 shrink-0 text-right font-semibold leading-6 text-good">{i+1}</span><div className="min-w-0 flex-1"><Disclosure item={item}/></div></li>)}
        </ol></dd>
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

export function Assessment({report,review,brief,url,loading,retry}:{
  report:Report;review?:Review;brief?:Brief;url:string;loading:boolean;retry:()=>void
}){
  const t=useLabels();
  const names:Record<string,string>={revenue_yoy:t("Revenue","营收"),operating_margin:t("Operating margin","营业利润率"),
    net_margin:t("Net margin","净利率"),fcf_margin:t("FCF margin","自由现金流率")};
  const moves=annualSignals(report).map(({id,delta})=>names[id]+" "+(delta>0?"+":"")+delta.toFixed(1)+(id==="revenue_yoy"?"%":t(" pp"," 个百分点"))).join(" · ");
  const {quality}=annualReading(report,t("en","zh")==="en");
  const lead=!report.annualChanged?brief?.sensitivity?.[0]:undefined;
  const share=lead&&lead.impact<=.1?t("Largest line: "+lead.name+", "+pct(lead.impact*10)+" of sales","最大业务："+lead.name+"，占营收 "+pct(lead.impact*10)):undefined;
  const rows:PointRow[]=[
    {label:t("How good is the business?","这门生意怎么样"),...review?.business,data:share},
    {label:t("What moved the results?","业绩为什么变化"),...review?.drivers,data:moves},
    {label:t("Can the profit be trusted?","利润可不可靠"),claim:quality.claim||review?.quality?.claim,why:review?.quality?.why,data:quality.data},
    {label:t("Will the strategy work?","战略能不能兑现"),...review?.strategy},
    {label:t("What could go wrong?","最大的风险在哪"),...review?.exposure},
    {label:t("What does the latest quarter say?","最新季度有什么变化"),...review?.interim},
    {label:t("What should I watch next?","接下来盯什么"),...review?.monitor}
  ];
  return <div className={panel+" space-y-4"} data-testid="overall-review">
    {review?<p className="text-base font-bold leading-7">{review.overall}</p>:
      <p role="status" className={hint}>{loading?t("Assessing the results…","正在分析经营表现…"):t("Assessment unavailable.","综合分析暂不可用。")}
      {!loading&&<button className="ml-2 text-good" onClick={retry}>{t("Retry","重试")}</button>}</p>}
    <Points rows={review?rows:rows.slice(2,3)}/>
    <div className={"flex flex-wrap gap-4 border-t border-line pt-3 "+hint}>
      <a href={url} target="_blank" rel="noreferrer" className="text-good">{t("Annual filing","年报依据")} ↗</a>
      {review?.interim&&report.filings.filter(f=>f.form==="10-Q").map(f=><a key={f.accession_number} href={f.document??f.url} target="_blank" rel="noreferrer" className="text-good">10-Q · {f.filing_date} ↗</a>)}
    </div>
  </div>;
}
