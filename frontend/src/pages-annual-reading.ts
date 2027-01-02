import type {Report} from "./pages-research";

// Conclusions drawn from the statements by rule. The claim never carries a figure.
// The figures behind it travel separately in `data`.
export type Reading={claim:string;data:string};
export function annualReading(report:Report,en:boolean):Record<"profit"|"cash"|"balance"|"quality",Reading>{
  const year=report.latest_fiscal_year;
  const val=(id:string,offset=0)=>report.financials?.rows.find(r=>r.metric_id===id)?.cells.find(c=>c.fiscal_year===(year??0)-offset)?.value??NaN;
  const t=(english:string,chinese:string)=>en?english:chinese;
  const fmt=(v:number,d=1)=>v.toLocaleString("en-US",{maximumFractionDigits:d});
  const usd=(v:number)=>(v<0?"−":"")+"$"+(Math.abs(v)>=1e9?fmt(Math.abs(v)/1e9,2)+"B":Math.abs(v)>=1e6?fmt(Math.abs(v)/1e6,0)+"M":fmt(Math.abs(v),2));
  const pct=(v:number)=>fmt(v*100)+"%";
  const growth=(id:string)=>val(id,1)>0?val(id)/val(id,1)-1:NaN;
  const line=(...parts:(string|false)[])=>parts.filter(Boolean).join(" · ");
  const shift=(label:string,a:number,b:number,format:(v:number)=>string)=>Number.isFinite(a)&&Number.isFinite(b)&&label+" "+format(a)+" → "+format(b);

  const sales=growth("revenue"),op=val("operating_income"),before=val("operating_income",1);
  const margin=op/val("revenue"),prior=before/val("revenue",1);
  const steady=Math.abs(margin-prior)<.003;
  const profit=![sales,margin,prior].every(Number.isFinite)?"":
    op<0?(op<before?t("The core business loses money and the loss widened.","主业仍在亏损，而且亏得更多了。"):t("The core business still loses money, but the loss narrowed.","主业还在亏损，不过亏损在收窄。")):
    before<0?t("The core business moved from loss to profit.","主业扭亏为盈。"):
    sales>=.01?(steady?t("Sales grew and the company kept about the same share of each sale as profit.","收入在增长，每笔生意的赚钱能力基本没变。"):
      margin>prior?t("Growth is turning into profit. Each sale now earns more than a year ago.","增长变成了利润，每笔生意比去年更赚钱。"):
      op>before?t("Sales and profit both grew, but each sale earned less.","收入和利润都在涨，但每笔生意赚得比去年少。"):
        t("Sales grew but profit did not. Costs rose faster than income.","卖得更多，赚得却更少，成本涨得比收入快。")):
    sales<=-.01?(margin>prior&&!steady?t("Sales shrank, and tighter costs kept each sale more profitable.","收入下滑，靠控制成本守住了利润率。"):
      t("Sales shrank and profitability gave no help.","收入下滑，赚钱能力也没有起色。")):
      steady?t("Sales and profitability barely moved.","收入和赚钱能力都基本原地踏步。"):
      margin>prior?t("Sales were flat and profitability improved.","收入持平，赚钱能力有所提高。"):t("Sales were flat and profitability slipped.","收入持平，赚钱能力却在下降。");

  const ocf=val("operating_cash_flow"),capex=val("capex"),fcf=val("free_cash_flow"),last=val("free_cash_flow",1);
  const less=fcf<last,spending=capex-val("capex",1),collected=ocf-val("operating_cash_flow",1);
  const cash=![ocf,fcf].every(Number.isFinite)?"":
    ocf<=0?t("Running the business uses up cash, so it depends on savings or new funding.","日常经营在消耗现金，要靠存款或外部资金支撑。"):
    fcf<0?t("The business brings in cash, but investment takes more than it earns.","经营能带来现金，但投入比赚到的还多。"):
    !Number.isFinite(last)?t("The business pays for its own investment and still has cash left.","经营赚到的现金够付投资，还有剩余。"):
    less?(spending>0&&collected>=0?t("Cash left over fell because the company invested more, not because it collected less.","剩余现金变少，是因为投资加大，不是因为回款变差。"):
      t("The business still funds itself, but it collected less cash than last year.","仍能自给自足，但收回来的现金比去年少。")):
      t("The business funds its own investment and has more cash left than last year.","经营赚到的现金够付投资，剩下的也比去年多。");

  const debt=val("net_debt"),owed=val("net_debt",1),total=val("total_debt");
  const returns=val("dividends_paid")+val("share_repurchases"),spare=fcf-returns;
  const coverage=val("interest_expense")>0?op/val("interest_expense"):NaN;
  const balance=Number.isFinite(coverage)&&coverage<1.5?
      t("Debt service is tight. Profit leaves little room after interest.","偿债压力偏大，利润付完利息后剩得不多。"):
    Number.isFinite(debt)&&debt<=0?t("Debt is not a concern. The company holds more cash than it owes.","债务不是问题，手上的现金比借款还多。"):
    fcf>=0&&returns>0&&spare<0?t("The company returned more to shareholders than it generated, so reserves or borrowing filled the gap.","发给股东的钱超过当年剩余现金，差额要靠存款或借款补。"):
    Number.isFinite(debt)&&Number.isFinite(owed)?(debt>owed?t("The debt burden grew, so future cash has more claims on it.","债务负担加重了，以后赚的现金要先顾还债。"):
      t("The debt burden eased, which leaves more room for a weak year.","债务负担在减轻，遇到差年份更有余地。")):"";

  const conversion=(i:number)=>val("net_income",i)>0?val("operating_cash_flow",i)/val("net_income",i):NaN;
  const a=conversion(0),b=conversion(1);
  const covered=report.red_flags.filter(f=>["watch","alert","ok"].includes(f.status));
  const flagged=covered.filter(f=>f.status!=="ok");
  const quality=Number.isFinite(a)?(a>=.95?(a<b-.05?t("Profit is still backed by cash, but less comfortably than a year ago.","利润仍有现金支撑，但没有去年那么充裕。"):flagged.length?t("Profit is backed by cash, although some warning checks need a look.","利润有现金支撑，但有几项预警需要核实。"):
      t("Profit is backed by cash and no warning check was triggered.","利润有现金支撑，也没有触发预警。")):
      t("Part of the profit has not turned into cash. Check unpaid invoices and stock first.","有一部分利润还没变成现金，先查客户欠款和库存。")):
    val("net_income")<0?t("The company reports a loss, so watch how long its cash can last.","公司处于亏损，重点看现金还能撑多久。"):"";

  return {
    profit:{claim:profit,data:line(Number.isFinite(sales)&&t("Revenue ","营收 ")+(sales>0?"+":"")+pct(sales),shift(t("Operating margin","营业利润率"),prior,margin,pct))},
    cash:{claim:cash,data:line(Number.isFinite(ocf)&&t("Operating cash ","经营现金流 ")+usd(ocf),Number.isFinite(capex)&&t("Capital spending ","资本开支 ")+usd(capex),Number.isFinite(fcf)&&t("Free cash flow ","自由现金流 ")+usd(fcf))},
    balance:{claim:balance,data:line(Number.isFinite(debt)?t("Net debt ","净债务 ")+usd(debt):Number.isFinite(total)&&t("Total debt ","总债务 ")+usd(total),
      Number.isFinite(coverage)&&t("Interest covered ","利息保障 ")+fmt(coverage)+"×",Number.isFinite(returns)&&returns>0&&t("Dividends and buybacks ","分红与回购 ")+usd(returns))},
    quality:{claim:quality,data:line(Number.isFinite(b)?shift(t("Operating cash / net income","经营现金流 / 净利润"),b,a,v=>fmt(v,2)+"×"):Number.isFinite(a)&&t("Operating cash / net income ","经营现金流 / 净利润 ")+fmt(a,2)+"×",
      !!covered.length&&t("Warning checks triggered ","触发预警 ")+flagged.length+" / "+covered.length)}
  };
}
