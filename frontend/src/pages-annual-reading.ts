import type {Report} from "./pages-research";

export function annualReading(report:Report,en:boolean){
  const year=report.latest_fiscal_year;
  const val=(id:string,offset=0)=>report.financials?.rows.find(r=>r.metric_id===id)?.cells.find(c=>c.fiscal_year===(year??0)-offset)?.value??NaN;
  const delta=(id:string)=>val(id)-val(id,1);
  const t=(english:string,chinese:string)=>en?english:chinese;
  const fmt=(v:number)=>v.toLocaleString("en-US",{maximumFractionDigits:2});
  const usd=(v:number)=>Math.abs(v)>=1e6?fmt(Math.abs(v)/1e6)+t(" million USD"," 百万美元"):fmt(Math.abs(v))+t(" USD"," 美元");
  const move=(d:number)=>d===0?t("was unchanged","持平"):(d>0?t("rose by ","增加 "):t("fell by ","减少 "))+usd(d);
  const op=delta("operating_income"),sales=delta("revenue"),gross=delta("gross_profit");
  const profit=[op,sales,gross].every(Number.isFinite)?
    t("Sales "+move(sales)+", gross profit "+move(gross)+" and operating profit "+move(op)+". Expenses between gross and operating profit "+move(gross-op)+".",
    "营收"+move(sales)+"，毛利润"+move(gross)+"，营业利润"+move(op)+"。从毛利润到营业利润之间的净费用"+move(gross-op)+"。"):"";
  const ocf=delta("operating_cash_flow"),capex=delta("capex"),fcf=delta("free_cash_flow");
  const cash=[ocf,capex,fcf].every(Number.isFinite)&&Math.abs(ocf-capex-fcf)<1?
    t("Operating cash "+move(ocf)+". Capital spending "+move(capex)+", so free cash flow "+move(fcf)+".",
      "经营现金流"+move(ocf)+"，资本开支"+move(capex)+"，两者相抵后自由现金流"+move(fcf)+"。"):"";
  const debt=delta("net_debt"),returns=val("dividends_paid")+val("share_repurchases"),surplus=val("free_cash_flow")-returns;
  let balance=Number.isFinite(debt)?t("Net debt "+move(debt)+". ","净债务"+move(debt)+"。"):"";
  if(Number.isFinite(surplus)&&returns>0&&val("free_cash_flow")>=0){
    balance+=t("Dividends and repurchases totaled "+usd(returns)+". Free cash flow "+(surplus>=0?"exceeded this by ":"fell short by ")+usd(surplus)+".",
      "分红与回购合计 "+usd(returns)+"。按当年自由现金流计算，"+(surplus>=0?"覆盖后余下 ":"资金缺口为 ")+usd(surplus)+"。");
  }
  const conversion=(i:number)=>val("net_income",i)>0?val("operating_cash_flow",i)/val("net_income",i):NaN;
  const a=conversion(0),b=conversion(1);
  const covered=report.red_flags.filter(f=>["watch","alert","ok"].includes(f.status));
  const flagged=covered.filter(f=>f.status!=="ok");
  const quality=(Number.isFinite(a)&&Number.isFinite(b)?
    t("Operating cash per dollar of net income moved from "+fmt(b)+" to "+fmt(a)+". ","每 1 美元净利润对应的经营现金由 "+fmt(b)+" 美元变为 "+fmt(a)+" 美元。"):"")+
    (covered.length?t(flagged.length+" of "+covered.length+" assessed warning checks triggered. ","可评估的 "+covered.length+" 项红旗检测中有 "+flagged.length+" 项触发预警。"):"")+
    (a<b?t("Check whether inventories or slower collections explain the lower conversion.","现金转化走弱，下一步应核查存货占用和应收款回收速度。"):a>b?t("Check whether the improvement came from recurring collections or a temporary release of working capital.","要判断现金转化的改善能否延续，可区分持续回款与一次性释放营运资金的影响。"):"");
  return {profit,cash,balance,quality};
}
