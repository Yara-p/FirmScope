import {Term} from "./components/MetricInfo";
import { useLanguage } from "./i18n/language";
import type { Report } from "./pages-research";

// Mix keeps conventional research and market terms in English in Chinese prose.
const financialLabels = new Set([
  "Revenue","Revenue growth","Net income","Operating income","Gross margin","Operating margin",
  "Net margin","FCF margin","FCF yield","Operating cash flow","Free cash flow","Capital spending",
  "R&D","Diluted EPS","Interest coverage","Interest expense","Current ratio","Net debt / EBITDA",
  "Total debt","Net debt","Market cap","Cost of equity","After-tax cost","Terminal growth",
  "Bear","Base","Bull","DCF Scenario Analysis","Implied growth","Revenue 3Y CAGR","Revenue 5Y CAGR",
  "Coupon","Maturity","Principal","Spread (bp)","Duration","Price","Growth","Margin",
]);
export function useLabels() {
  const lang = useLanguage();
  return (en:string,zh:string,mix?:string)=>lang==="en"?en:lang==="mix"?mix??(financialLabels.has(en)?en:zh):zh;
}
export const panel = "rounded-xl border border-line bg-card p-4 sm:p-5";
export const hint = "text-xs leading-5 text-muted";
export const field = "mt-1 w-full rounded-lg border border-line bg-page px-2.5 py-2 text-base text-ink outline-good";
export const fmt = (n:number|null|undefined, digits=2) => n==null || !Number.isFinite(n) ? "—"
  : n.toLocaleString("en-US",{maximumFractionDigits:digits,minimumFractionDigits:digits});
export const pct = (v:number|null|undefined) => v!=null && Number.isFinite(v)?fmt(v*100)+"%":"—";
export const usd = (v:number|null|undefined) => v!=null && Number.isFinite(v)?"$"+fmt(v):"—";
export const amount = (r:Report|undefined, id:string) =>
  r?.financials?.rows.find(x=>x.metric_id===id)?.cells.at(-1)?.value ?? NaN;
export function Stats({items,ids}:{ids:string[];items:[string,string][]}) {
  return <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
    {items.map(([key,value],i)=><div className="rounded-lg bg-page px-3 py-2.5" key={key}>
      <dt className={hint}><Term label={key} id={ids[i]}/></dt><dd className="num break-words text-base font-semibold sm:text-lg">{value}</dd>
    </div>)}
  </dl>;
}
export function download(name:string,text:string) {
  const url=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
  const a=document.createElement("a");
  a.href=url; a.download=name; a.click();
  setTimeout(()=>URL.revokeObjectURL(url),10000);
}
export function csv(name:string,rows:(string|number|null)[][]) {
  const encode=(v:number|string|null)=>typeof v==="string" ? '"'+(/^[\s]*[=+@-]/.test(v)?"'":"")+v.replaceAll('"','""')+'"' : Number.isFinite(v)?v:"";
  download(name+".csv","\uFEFF"+rows.map(r=>r.map(encode).join(",")).join("\r\n"));
}
