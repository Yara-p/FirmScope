import type {ReactNode} from "react";
import {createPortal} from "react-dom";
import {useEffect,useId,useRef,useState} from "react";
import {useLanguage} from "../i18n/language";
import {guide,reading} from "../metric-guide";

import {lesson as explain} from "../metric-lessons";

export default function MetricInfo({id,label,description,formula,checks,tip,lesson}:{lesson?:ReactNode;checks?:string[];tip?:string;id?:string;label:string;description?:string;formula?:string}){
  const en=useLanguage()==="en";
  const [open,set]=useState(false);
  const title=useId();
  const modal=useRef<HTMLDialogElement>(null);
  useEffect(()=>{if(open)modal.current?.showModal();},[open]);
  const key=id?.startsWith("debt_principal_maturing_")?"maturity_due":id;
  const entry=key?guide[key]:undefined;
  const calc=formula??entry?.[en?0:1];
  const text=description??(key?reading(key,en):"");
  const points=description?undefined:explain(key,en);
  const name=(en?"About ":"了解")+label;
  return <>
    <button type="button" aria-label={name} title={name} aria-haspopup="dialog"
      className={lesson?"inline-flex shrink-0 items-center gap-1 text-xs text-good hover:underline":"inline-flex size-5 shrink-0 items-center justify-center rounded-full align-top text-[14px] font-normal leading-none text-muted hover:bg-neutral-soft hover:text-ink focus-visible:outline-good"}
      onClick={event=>{event.stopPropagation();event.preventDefault();set(true)}}>ⓘ{lesson&&(en?" Strategy guide":" 策略详解")}</button>
    {open && createPortal(<dialog ref={modal} aria-labelledby={title} onClose={()=>set(false)}
      onClick={e=>{e.stopPropagation();if(e.target===e.currentTarget)modal.current?.close()}}
      className={(lesson?"w-[min(42rem,94vw)]":"w-[min(35rem,92vw)]")+" fixed inset-0 m-auto max-h-[85dvh] overflow-y-auto rounded-2xl border border-line bg-card text-ink shadow-xl backdrop:bg-black/50"}>
      <div className="space-y-4 p-5 text-left text-sm font-normal leading-6">
        <div className="sticky top-0 z-10 flex items-start justify-between gap-3 bg-card py-2">
          <h3 id={title} className="text-base font-semibold">{label}</h3>
          <button type="button" aria-label={en?"Close":"关闭"} className="size-7 shrink-0 rounded-full bg-page text-lg" onClick={()=>modal.current?.close()}>×</button>
        </div>
        {points?<MetricLesson points={points}/>:!lesson&&<div><div className="mb-1 text-xs text-muted">{en?"What it means · high and low":"含义与高低解读"}</div>{text}</div>}
        {lesson}
        {calc && <div><div className="mb-1 text-xs text-muted">{en?"Formula or source":"计算公式与口径"}</div>
          <p className="rounded-lg bg-page px-3 py-2 text-xs leading-6 [overflow-wrap:anywhere]">{calc}</p></div>}
        {checks&&<div><div className="mb-1 text-xs text-muted">{en?"Current values and thresholds":"当前数值与筛选门槛"}</div>
          <ul className="rounded-lg bg-page p-3 text-xs leading-6 space-y-1">{checks.map(line=><li key={line}>{line}</li>)}</ul></div>}
        {checks&&<p className="text-xs leading-5 text-muted">{en?"Thresholds are editable and include equality. A dash is excluded. A full pass requires all three checks. The screen does not predict returns.":"门槛可调整，等于门槛也算达标。缺数据用横线表示，不计入分母。只有三项都达标才算整套策略通过，结果不能预测实际收益。"}</p>}
        {tip&&<div><div className="mb-1 text-xs text-muted">{en?"Current result":"现在的结果"}</div>{tip}</div>}
      </div>
    </dialog>,document.body)}
  </>;
}

export function MetricLesson({points}:{points:NonNullable<ReturnType<typeof explain>>}){
  const en=useLanguage()==="en";
  return <dl className="space-y-2.5">{([[en?"What it is":"是什么",points.what],[en?"Why it matters":"为什么重要",points.why],[en?"How to read it":"怎么看",points.how]] as const).map(([title,copy])=><div key={title}>
    <dt className="text-xs font-semibold text-good">{title}</dt><dd className="leading-6">{copy}</dd></div>)}</dl>;
}

export function Term({id,label,tip}:{id:string;label:string;tip?:string}){
  return <span className="flex items-start justify-between gap-1"><span>{label}</span><MetricInfo id={id} label={label} tip={tip}/></span>;
}
