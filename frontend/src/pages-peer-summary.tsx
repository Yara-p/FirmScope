import {fmt,panel,pct,useLabels,hint} from "./pages-common";

type Stat={n:number|null;mid:number|null;count:number};
type Props={growthSample:number[];ticker:string;metrics:Record<string,Stat>;census?:Record<string,number>;trend?:Record<string,number>;quarter?:string;year?:string;size:number;sameYear:boolean};
export function PeerSummary({growthSample,ticker,metrics,census,trend,quarter,year,size,sameYear}:Props){
  const t=useLabels();
  function gap(key:string){
    const row=metrics[key];
    return row&&row.n!=null&&row.mid!=null&&row.count>=3?row.n-row.mid:null;
  }
  const sales=gap("revenue_yoy"),margin=gap("operating_margin"),cash=gap("fcf_margin"),debt=gap("net_debt_to_ebitda");
  function compare(key:string,label:string,unit="pp"){
    const d=gap(key);
    if(d==null)return "";
    const mid=metrics[key].mid;
    const multiple=unit==="x";
    const format=(n:number|null)=>multiple?fmt(n)+"×":pct(n);
    const value=format(metrics[key].n);
    const delta=fmt(Math.abs(d)*(multiple?1:100))+(multiple?"×":t(" pp"," 个百分点"));
    return label+" "+value+t(" vs. median ","，中位数 ")+format(mid)+(Math.abs(d)<.00005?t(" (in line)","（持平）"):
      (d>0?t(" · above by ","，高出 "):t(" · below by ","，低于 "))+delta)+t(". ","。");
  }
  const growth=sales==null||margin==null?"":sales>=0&&margin>=0?
    t("Growth and margins both hold up against peers. Check whether cash generation confirms that position.","增长和营业利润率都不低于同行中位数。还要看现金流能否印证这一优势。"):
    sales<0&&margin>=0?t("Margins hold up despite slower growth. Check whether pricing or cuts in investment explain this gap.","增长较慢，营业利润率仍有相对优势。可进一步区分提价、成本控制和缩减投入的影响。"):
    sales>=0?t("Sales growth outpaces profitability. Compare discounting and cost growth before treating it as a durable advantage.","营收增速不低于同行中位数，利润率却偏低。要核查折扣和成本变化，判断增量销售能否带来相应利润。"):
    t("Both lag the comparison group. Check volume and fixed costs separately to distinguish demand pressure from operating leverage.","两项均落后于比较组。分别查销量和固定成本变化，区分需求走弱与产能利用不足的影响。");
  const funding=cash==null||debt==null?"":debt>0&&cash<0?
    t("Weaker cash generation coincides with higher leverage. Check upcoming maturities against cash after investment.","自由现金流率偏低且杠杆偏高，需要将投资后剩余现金与到期还款逐期核对。"):
    debt<=0&&cash>=0?t("Cash conversion and leverage both compare favorably. Check whether deferred capital spending lifted cash flow.","现金转化和杠杆均有相对优势。要确认是否有资本开支推迟，暂时抬高了现金流。"):
    cash<0?t("Lower leverage gives breathing room, but a weak cash margin warrants a review of working capital.","杠杆相对较低，现金流率却偏弱。应先查库存和应收账款对资金的占用。"):
    t("Higher leverage raises the stakes for maintaining cash margins. Test how much coverage remains if demand slows.","自由现金流率有优势，但杠杆也更高。需检验需求放缓后，现金对偿债的保障还剩多少。");
  const rows=[
    [t("Growth and profitability","增长与盈利"),compare("revenue_yoy",t("Revenue growth","营收增速"))+compare("operating_margin",t("Operating margin","营业利润率"))+growth],
    [t("Cash and leverage","现金与杠杆"),compare("fcf_margin",t("FCF margin","自由现金流率"))+compare("net_debt_to_ebitda",t("Net debt / EBITDA","净债务 / EBITDA"),"x")+funding]
  ].filter(([,s])=>s);
  const advancing=growthSample.filter(v=>v>0).length;
  const q=census?.revenue_yoy_q,cagr=trend?.revenue_cagr_5y;
  return <section className={panel+" space-y-3"} data-testid="industry-summary">
    <h3 className="font-semibold">{t("Industry assessment","行业小结")} · {ticker}</h3>
    {(q!=null||cagr!=null)&&<p className="text-sm leading-6">
      {q!=null&&t("QFR sales growth in "+quarter+" was "+pct(q)+" year over year. ","QFR "+quarter+" 行业销售额同比变动 "+pct(q)+"。")}
      {cagr!=null&&t("The "+year+" Damodaran group’s five-year sales CAGR was "+pct(cagr)+". ","Damodaran "+year+" 行业样本的五年营收复合增速为 "+pct(cagr)+"。")}
      {q!=null&&cagr!=null&&t("The samples and horizons differ, so the gap alone cannot establish acceleration.","两套数据的行业范围和期限不同，无法单凭差值判断景气加速或放缓。")}
    </p>}
    {growthSample.length>=3&&<p className="text-sm leading-6">
      {t("Of "+growthSample.length+" peers reporting comparable sales, "+advancing+" grew ("+pct(advancing/growthSample.length)+"). ",
        growthSample.length+" 家有可比营收数据的样本中，"+advancing+" 家实现正增长，占 "+pct(advancing/growthSample.length)+"。")}
      {advancing>growthSample.length/2?t("Growth reached a majority of peers. Compare margins to see who retained the benefit.","多数样本营收增长。可结合利润率判断哪些企业把增长转化成了盈利。"):
        t("At least half reported flat or lower sales. Large firms can still lift the aggregate.","至少一半样本营收持平或下降。即使行业合计增长，也可能由少数大型企业带动。")}
    </p>}
    {rows.map(([label,text])=><div key={label} className="grid gap-1 sm:grid-cols-[8rem_1fr]"><h4 className={hint}>{label}</h4><p className="text-sm leading-6">{text}</p></div>)}
    <p className={hint}>{t("Comparison group","比较组")} · {size} {sameYear?t("same-year peers","家同财年样本"):t("latest annual filings","家样本的各自最新财年")} · {t("Snapshot figures. A comparison requires a reported value and at least three peers for that measure.","采用年报快照。仅在本标的有数据且该指标至少有三家可比样本时作判断。")}</p>
  </section>;
}
