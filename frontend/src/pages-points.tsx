import type {ReactNode} from "react";

// One shape for every summary: conclusion, then the reasoning, then the figures in small type.
export type PointRow={label:string;claim?:string;why?:string;data?:string;extra?:ReactNode};
export function Points({rows}:{rows:PointRow[]}){
  const shown=rows.filter(r=>r.claim||r.why);
  return <ol className="divide-y divide-line">{shown.map((r,i)=><li key={r.label} className="flex gap-3 py-3 first:pt-0 last:pb-0">
    <span className="num h-fit rounded-md bg-good-soft px-2 py-0.5 text-xs font-semibold leading-5 text-good">{i+1}</span>
    <div className="min-w-0 flex-1 space-y-1">
      <h4 className="text-xs font-semibold leading-6 text-muted">{r.label}</h4>
      {r.claim&&<p className="text-[15px] font-semibold leading-7">{r.claim}</p>}
      {r.why&&<p className="text-sm leading-7">{r.why}</p>}
      {r.extra}
      {r.data&&<p className="num text-xs leading-5 text-muted">{r.data}</p>}
    </div>
  </li>)}</ol>;
}
