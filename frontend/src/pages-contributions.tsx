import type {ProductShare} from "./pages-mix";
import MetricInfo from "./components/MetricInfo";
import {useState} from "react";
import SegmentsModule from "./components/research/SegmentsModule";
import type {Segments} from "./lib/research";
import {useTranslation} from "./i18n/language";
import {hint, pct, useLabels} from "./pages-common";
import {formatMoney} from "./lib/format";

type Unit={name:string;member:string;revenue:number;profit?:number;derived?:boolean};
export type ContributionGroup={
  axis:"product"|"segment";end:string;measure:"operating"|"gross"|"revenue";
  source?:string;currency?:string;sales:number;total:number;rows:Unit[];
};

const dollar=(v:number)=>Math.abs(v)<1e6?v.toLocaleString("en-US",{style:"currency",currency:"USD",maximumFractionDigits:0}):formatMoney(v);

type Measure=ContributionGroup["measure"];

const palette=["#3478d4","#109982","#e79a27","#8964cd","#dc6275","#4aaaca","#a47b58","#9aab45"];
type Slice={key:string;name:string;ratio:number;amount?:string;detail?:string;adjustment?:boolean};

function RevenueDonut({items,title}:{items:Slice[];title:string}){
  const t=useLabels();
  const [focus,setFocus]=useState<string>();
  const active=items.find(item=>item.key===focus);
  const color=(i:number)=>items[i].adjustment?"#94a3b8":palette[i%palette.length];
  let offset=0;
  return <div className="mt-4 flex flex-wrap items-center justify-center gap-x-6 gap-y-3">
    <div className="relative w-44 shrink-0">
      <svg role="img" aria-label={title+" · "+items.map(r=>r.name+" "+pct(r.ratio)).join(", ")} viewBox="0 0 120 120" className="block w-full -rotate-90" onMouseLeave={()=>setFocus(undefined)}>
        <circle cx="60" cy="60" r="46" fill="none" className="stroke-neutral-soft" strokeWidth="20"/>
        {items.map((item,i)=>{
          const start=offset, size=item.ratio*100;
          offset+=size;
          if(!size)return null;
          const arc=size-Math.min(.38,size*.1);
          return <circle key={item.key} cx="60" cy="60" r="46" pathLength="100" fill="none"
            stroke={color(i)} strokeWidth={active===item?24:20} opacity={!active||active===item?1:.45}
            strokeDasharray={arc+" "+(100-arc)} strokeDashoffset={-start}
            onMouseEnter={()=>setFocus(item.key)} onClick={()=>setFocus(item.key)}/>;
        })}
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
        <span className={hint}>{t("Revenue share","营收占比")}</span>
        <strong className="num text-xl">{active?pct(active.ratio):"100%"}</strong>
      </div>
    </div>
    <ul className="min-w-0 flex-1 basis-64 divide-y divide-line">
      {items.map((item,i)=><li key={item.key}>
        <button type="button" className={"flex w-full items-center gap-2 rounded-md px-1.5 py-2.5 text-left text-sm hover:bg-neutral-soft "+(active===item?"bg-neutral-soft":"")}
          onMouseEnter={()=>setFocus(item.key)} onMouseLeave={()=>setFocus(undefined)}
          onFocus={()=>setFocus(item.key)} onBlur={()=>setFocus(undefined)} onClick={()=>setFocus(item.key)}>
          <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{backgroundColor:color(i)}}/>
          <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{item.name}
            {item.detail&&<span className={"block "+hint}>{item.detail}</span>}
          </span>
          {item.amount&&<span className="num text-xs text-muted">{item.amount}</span>}
          <strong className="num min-w-14 text-right">{pct(item.ratio)}</strong>
        </button>
      </li>)}
    </ul>
  </div>;
}

function ContributionBars({group:g,measure,label,form}:{form:string;group:ContributionGroup;measure:Measure;label:string}){
  const t=useLabels(),tr=useTranslation();
  const money=(v:number)=>!g.currency||g.currency==="USD"?dollar(v):g.currency+" "+(v/1e6).toLocaleString("en-US",{maximumFractionDigits:1})+"M";
  const revenue=measure==="revenue";
  const total=revenue?g.sales:g.total;
  const rows=g.rows.flatMap(row=>{
    const value=revenue?row.revenue:row.profit;
    return value==null?[]:[{key:row.member,name:tr(row.name),value,adjustment:false}];
  });
  const gap=total-rows.reduce((sum,row)=>sum+row.value,0);
  if(Math.abs(gap)>.5)rows.push({key:"adjustment",name:t("Reconciliation","合并调整"),value:gap,adjustment:true});
  // Losses and corporate adjustments extend left of zero. Positive shares
  // can exceed 100% when another business reports a loss.
  const negative=Math.max(0,...rows.map(x=>-x.value));
  const range=negative+Math.max(0,total,...rows.map(x=>x.value))||1;
  const zero=negative/range*100;
  const donut=revenue&&total>0&&!negative&&rows.filter(r=>r.value>0).length>=2;
  const title=g.axis==="product"?t("By product or service","按产品 / 服务"):t("By reportable segment","按报告分部");
  return <section className="rounded-lg border border-line bg-card p-4">
    <header className="flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="text-sm font-semibold">
        {title}
      </h3>
      {g.source?.startsWith("https://www.sec.gov/Archives/")?<a className="text-xs text-good" href={g.source} target="_blank" rel="noreferrer">{form} · {g.end} ↗</a>:<span className={hint}>{form} · {g.end}</span>}
    </header>
    <div className="mt-3 flex items-baseline gap-2 text-xs text-muted">
      {label}<MetricInfo id={measure==="revenue"?"revenue":measure==="gross"?"gross_profit":"operating_income"} label={label}/><b className="num text-lg text-ink">{money(total)}</b>
      {total>0 && <span className="ml-auto">{t("Share of total","占合计比例")}<MetricInfo id="segment" label={t("Share of total","占合计比例")}/></span>}
    </div>
    {donut?<RevenueDonut title={title} items={rows.map(row=>({...row,ratio:row.value/total,amount:money(row.value)}))}/>:<ul className="mt-3 space-y-3">
      {rows.map(row=><li key={row.key}>
        <div className="flex items-baseline gap-2 text-sm">
          <span className="mr-auto min-w-0 [overflow-wrap:anywhere]">{row.name}</span>
          <span className="num text-xs text-muted">{money(row.value)}</span>
          {total>0 && <strong className="num min-w-16 text-right">{pct(row.value/total)}</strong>}
        </div>
        <div className="relative mt-1.5 h-2 rounded-full bg-neutral-soft" aria-hidden="true">
          <div className={"absolute h-full rounded-full "+(row.value<0?"bg-down":row.adjustment?"bg-muted":"bg-good")}
            style={{left:(zero+Math.min(0,row.value)/range*100)+"%",width:Math.abs(row.value)/range*100+"%"}}/>
          {zero>0 && <span className="absolute -top-0.5 h-3 w-px bg-muted" style={{left:zero+"%"}}/>}
        </div>
      </li>)}
    </ul>}
    {!revenue && g.rows.some(x=>x.derived) && <p className={hint+" mt-3"}>
      {t("Gross profit is calculated from revenue less cost of sales.","毛利润由营业收入减去营业成本计算。")}
    </p>}
  </section>;
}

export default function SegmentCharts({segments,groups,form="10-K"}:{form?:string;segments?:Segments;groups:ContributionGroup[]}){
  const t=useLabels();
  const [selected,select]=useState<Measure>("revenue");
  const labels={revenue:t("Revenue","营收"),operating:t("Operating income","营业利润"),gross:t("Gross profit","毛利润")};
  const measures=(["revenue","operating","gross"] as const).filter(m=>m==="revenue" ||
    groups.some(g=>g.measure===m && g.rows.length && g.rows.every(row=>row.profit!=null)));
  const active=measures.includes(selected)?selected:"revenue";
  const visible=groups.filter(g=>active==="revenue" || (g.measure===active && g.rows.every(row=>row.profit!=null)));
  return <div className="space-y-3">
    {measures.length>1 && <div role="group" aria-label={t("Segment metric","分部指标")}
      className="inline-flex flex-wrap gap-1 rounded-lg bg-neutral-soft p-1">
      {measures.map(m=><button key={m} type="button" aria-pressed={active===m} onClick={()=>select(m)}
        className="rounded-md px-3 py-1.5 text-xs font-medium text-muted hover:text-ink aria-pressed:bg-card aria-pressed:text-good aria-pressed:shadow-sm">
        {labels[m]}
      </button>)}
    </div>}
    {active==="revenue" && segments?.primary ? <SegmentsModule segments={segments}/> :
      <div className={"grid items-start gap-3 "+(visible.length>1?"lg:grid-cols-2":"")}>
        {visible.map(g=><ContributionBars form={form} key={g.axis} group={g} measure={active} label={labels[active]}/>)}
      </div>}
  </div>;
}

export function ProductMix({rows,url,form}:{rows:ProductShare[];url:string;form:string}){
  const t=useLabels();
  const terms={near:t("Nearly ","接近 "),over:t("Over ","超过 "),under:t("Under ","低于 "),about:t("About ","约 "),
    exact:"",atLeast:t("At least ","至少 "),atMost:t("At most ","至多 ")};
  const basis=rows[0].basis;
  const title=basis?t("Share of "+basis,basis+"占比"):t("Product mix · share of sales","产品组合 · 销售额占比");
  const exact=rows.every(r=>r.qualifier==="exact"&&r.basis===basis&&r.year===rows[0].year);
  const sum=rows.reduce((v,r)=>v+r.value,0);
  const slices:Slice[]=rows.map(r=>({key:String(r.index),name:r.label,ratio:r.value/100,detail:r.examples!==r.label?r.examples:undefined}));
  if(sum<99.999)slices.push({key:"other",name:t("Remaining sales","其余销售额"),ratio:(100-sum)/100,adjustment:true});
  const donut=exact&&sum<=100.00001&&slices.length>1;
  return <section className="space-y-4 rounded-lg border border-line bg-card p-4">
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-sm font-semibold">{title} <MetricInfo id="segment" label={title}/></h3>
      <a className="text-xs text-good" href={url} target="_blank" rel="noreferrer">{form} · {rows[0].year} ↗</a>
    </header>
    {donut?<RevenueDonut title={title} items={slices}/>:rows.map(({value,label,qualifier,examples,index})=><div key={index} className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <b>{label}</b><strong className="num shrink-0">{terms[qualifier]}{value}%</strong>
      </div>
      <div className="relative h-2 rounded-full bg-neutral-soft" aria-hidden="true">
        <div className="h-full rounded-full bg-good" style={{width:value+"%"}}/>
        {qualifier!=="exact"&&<span className="absolute -top-1 h-4 border-r-2 border-dashed border-ink" style={{left:value+"%"}}/>}
      </div>
      {examples&&examples!==label&&<p className={hint}>{examples}</p>}
    </div>)}
    {!donut&&<p className={hint}>{basis?t("Only the listed categories are shown. Their shares may total less than 100%.","只列出原文对应的类别，占比合计可能不足 100%。"):t("Product categories can cross reporting segments. Dashed marks show disclosed estimates or bounds.",
      "产品分类可跨越报告分部，两种口径不能相加。虚线标出年报披露的近似值或界限。")}</p>}
  </section>;
}
