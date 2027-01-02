import {Points} from "./pages-points";
import {useLanguage} from "./i18n/language";
import {useIndustryReview,useLatestFilings} from "./pages-ai";
import {industryClaims,industryKeys,industryStats,type IndustryKey} from "./pages-industry";
import type {Directory,Filings} from "./pages-research";
import {fmt,hint,panel,pct,useLabels} from "./pages-common";

// The whole industry first, then where this company stands in it.
// Conclusions and reasoning may come from filings and public articles.
// Every figure comes from the peer table, the QFR or the Damodaran files.
export function PeerSummary({directory,cik,ticker,data,industry,census,quarter,year}:{
  directory:Directory;cik:string;ticker:string;data?:Filings;industry?:Record<string,number>;census?:Record<string,number>;quarter?:string;year?:string
}){
  const t=useLabels(),lang=useLanguage()==="en"?"en":"zh";
  const sic=directory.profiles?.[cik]?.sic;
  const {data:latest}=useLatestFilings(cik,data);
  const {view,loading,retry}=useIndustryReview(cik,latest,sic,lang);
  if(!sic)return null;
  const stats=industryStats(directory,cik,p=>p.sic===sic);
  const rules=industryClaims(stats,lang==="en",ticker);
  const m=stats.metrics;
  const join=(...parts:(string|false|null|undefined)[])=>parts.filter(Boolean).join(" · ");
  const versus=(key:string,label:string,multiple=false)=>{
    const row=m[key],show=(n:number)=>multiple?fmt(n)+"×":pct(n);
    return row?.n!=null&&row.mid!=null&&row.count>=3&&label+" "+show(row.n)+t(" vs. "," 对 ")+show(row.mid);
  };
  const figures:Partial<Record<IndustryKey,string>>={
    growth:join(stats.growthCount>=3&&t(stats.growing+" of "+stats.growthCount+" peers grew",stats.growthCount+" 家同行中 "+stats.growing+" 家增长"),
      m.revenue_yoy?.mid!=null&&t("Median growth ","增速中位数 ")+pct(m.revenue_yoy.mid),
      census?.revenue_yoy_q!=null&&"QFR "+quarter+" "+pct(census.revenue_yoy_q),
      industry?.revenue_cagr_5y!=null&&"Damodaran "+year+t(" five-year "," 五年年均 ")+pct(industry.revenue_cagr_5y),
      industry?.expected_revenue_growth_2y!=null&&t("expected next two years ","未来两年预期 ")+pct(industry.expected_revenue_growth_2y)),
    competition:join(stats.top!=null&&t("Top three hold ","前三名占 ")+pct(stats.top)+t(" of listed peers’ sales","（上市同行合计营收）")+" · "+stats.topNames.join(t(", ","、"))),
    barriers:join(m.operating_margin?.mid!=null&&m.operating_margin.count>=3&&t("Median operating margin ","营业利润率中位数 ")+pct(m.operating_margin.mid)+t(", middle half ","，中间一半公司在 ")+pct(m.operating_margin.low)+" – "+pct(m.operating_margin.high),
      stats.pooled!=null&&t("All peers combined ","同行合并计算 ")+pct(stats.pooled),
      m.roic?.mid!=null&&m.roic.count>=Math.max(3,stats.size/2)&&t("Median ROIC ","ROIC 中位数 ")+pct(m.roic.mid)),
    position:join(versus("revenue_yoy",t("Growth","增速")),versus("operating_margin",t("Operating margin","营业利润率")),versus("fcf_margin",t("FCF margin","自由现金流率")),
      !((m.net_debt_to_ebitda?.n??1)<=0&&(m.net_debt_to_ebitda?.mid??1)<=0)&&versus("net_debt_to_ebitda",t("Net debt / EBITDA","净债务 / EBITDA"),true))
  };
  const labels:Record<IndustryKey,string>={
    growth:t("Is the industry growing?","行业还在增长吗"),dependence:t("What does it depend on?","行业的依赖困境"),
    competition:t("Who holds the power?","竞争格局"),barriers:t("How hard is it to enter?","行业壁垒"),
    position:t(ticker+" against the whole industry",ticker+" 与整个行业相比"),watch:t("What could change the picture?","什么会改变格局")
  };
  const rows=industryKeys.map(key=>{
    const point=view?.points[key];
    // Company versus peers is arithmetic, so the rule decides the conclusion.
    const claim=key==="position"?rules.position??point?.claim:point?.claim??rules[key];
    const sources=point&&<p className="flex flex-wrap gap-x-3 text-xs">{point.refs.map(i=>view!.sources[i]).map(s=>
      <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="text-good hover:underline">{s.label} ↗</a>)}</p>;
    return {label:labels[key],claim,why:point?.why,data:figures[key],extra:sources};
  });
  return <section className={panel+" space-y-4"} data-testid="industry-summary">
    <h3 className="font-semibold">{t("Industry assessment","行业小结")}</h3>
    {view?<p className="text-base font-bold leading-7">{view.overall}</p>:<p role="status" className={hint}>
      {loading?t("Reading leading peers’ annual reports and public industry sources…","正在研读头部同行年报与公开行业资料…"):
        t("The full analysis is unavailable. Conclusions below come from peer data.","完整分析暂不可用，以下结论由同行数据得出。")}
      {!loading&&<button type="button" className="ml-2 text-good" onClick={retry}>{t("Retry","重试")}</button>}</p>}
    <Points rows={rows}/>
    <p className={hint}>{t("Peers are "+stats.size+" listed companies with the same SEC industry code. Private and foreign companies that do not file annual reports with the SEC are not counted.",
      "同行指 SEC 行业代码相同的 "+stats.size+" 家上市公司，不含未向 SEC 提交年报的私营和海外企业。")}</p>
  </section>;
}
