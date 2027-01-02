import {Term} from "./components/MetricInfo";
import {amount,hint,useLabels} from "./pages-common";
import type {Report} from "./pages-research";

const money=(v:number)=>Number.isFinite(v)?(v/1e6).toLocaleString("en-US",{maximumFractionDigits:3}):"—";

export function FinancialBridge({report,url}:{report:Report;url:string}){
  const t=useLabels();
  const notes=report.narratives?.["10-K"]?.notes;
  const n=notes?.years[notes.period];
  if(!notes||!n||report.annualChanged||report.filings.find(f=>f.form==="10-K")?.accession_number!==notes.accession||
    report.financials?.rows.find(r=>r.metric_id==="revenue")?.cells.at(-1)?.period_end!==notes.period)return null;
  const eb=amount(report,"ebitda"),op=amount(report,"operating_income"),debt=amount(report,"total_debt"),
    cash=amount(report,"cash_and_short_term_investments"),net=amount(report,"net_debt");
  const reported=eb===n.ebitda;
  const split=n.long!=null&&n.due!=null&&n.long+n.due===debt;
  const da=report.financials.rows.find(r=>r.metric_id==="ebitda")?.cells.at(-1)?.inputs?.depreciation_amortization as {value?:number}|undefined;
  const depreciation=da?.value??n.da;
  if(!Number.isFinite(eb)&&n.adjusted==null&&!Number.isFinite(debt))return null;
  return <div className="rounded-xl border border-line bg-card p-4 text-sm leading-6" data-testid="annual-reconciliation">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="font-semibold">{t("Annual reconciliation","年报口径核对")} · FY{report.latest_fiscal_year} <span className={hint}>{t("USD millions","百万美元")}</span></h4>
      <a href={url} target="_blank" rel="noreferrer" className="text-xs text-good">SEC 10-K ↗</a>
    </div>
    <div className="mt-3 grid gap-4 sm:grid-cols-2">
      <section className="space-y-1">
        <Term id="ebitda" label="EBITDA"/>
        <div className="num font-semibold">{money(eb)} <span className={hint}>{reported?t("Disclosed in the reconciliation","年报调节表披露"):Number.isFinite(eb)?t("Operating profit basis · estimate","按营业利润推算"):t("Unavailable","缺少计算依据")}</span></div>
        {!reported&&depreciation!=null&&op+depreciation===eb&&<p className={hint}>{t("Operating profit","营业利润")} {money(op)} + {t("D&A","折旧摊销")} {money(depreciation)} = {money(eb)}</p>}
        {n.adjusted!=null&&<div className="border-t border-line pt-2">
          <Term id="adjusted_ebitda" label={t("Adjusted EBITDA","调整后 EBITDA")}/>
          <span className="num">{money(n.adjusted)}</span> <span className={hint}>{t("Issuer adjustments vary. Excluded from multiples and leverage.","公司自行定义调整项，未用于估值倍数和杠杆计算。")}</span></div>}
      </section>
      <section className="space-y-1">
        <Term id="total_debt" label={t("Total debt","有息债务总额")}/>
        <div className="num font-semibold">{money(debt)} <span className={hint}>{n.noteDebt===debt?t("Agrees with the debt table","与债务披露表合计一致"):t("Consolidated balance sheet","合并资产负债表")}</span></div>
        {split&&<p className={hint}>{t("Due within a year","一年内到期及短期借款")} {money(n.due!)} + {t("Long-term portion","非流动部分")} {money(n.long!)} = {money(debt)}</p>}
        {Number.isFinite(cash)&&Number.isFinite(net)&&<div className="border-t border-line pt-2">
          <Term id="net_debt" label={t("Net debt","净债务")}/>
          <p className="num">{money(debt)} − {money(cash)} = {money(net)}</p>
          <p className={hint}>{n.combined!=null&&n.restricted!=null&&n.combined-n.restricted===cash?
            t("Cash including restricted amounts","含受限资金的现金合计")+" "+money(n.combined)+" − "+t("restricted cash","受限现金")+" "+money(n.restricted)+" = "+money(cash):
            t("Deduct cash and short-term investments from debt.","从有息债务中扣除现金及短期投资。")}</p></div>}
      </section>
    </div>
  </div>;
}
