import {PeerSummary} from "./pages-peer-summary";
import MetricInfo,{Term} from "./components/MetricInfo";
import { companyName,aliases } from "./i18n/public-data";
import { useLanguage,useTranslation } from "./i18n/language";
import Module from "./components/Module";
import { Fragment, useState } from "react";
import type { Directory, Entry, Profile, Report } from "./pages-research";
import { formatValue } from "./lib/format";
import { amount, csv, download, field, hint, panel, pct, Stats, useLabels } from "./pages-common";
import { median } from "./pages-models";

export function Overview({profile:p,report}:{profile?:Profile;report?:Report}) {
  const t=useLabels(),tr=useTranslation();
  const end=p?.end?.length===4 ? p.end.slice(0,2)+"–"+p.end.slice(2):"—";
  const eps=amount(report,"eps_diluted");
  const money=(key:string)=>Number.isFinite(amount(report,key))?formatValue(amount(report,key),"USD"):"—";
  return <section className={panel+" mb-4 space-y-3"}>
    <div className="flex flex-wrap justify-between gap-2">
      <h3 className="font-semibold">{tr(p?.industry)||t("SEC registration","SEC 注册数据")}</h3>
      <span className="text-sm text-muted">{p?.exchange}</span>
    </div>
    <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
      {p?.sic && <span>{tr(p.industry)} <span className="text-muted">· SIC {p.sic}</span></span>}
      {p?.location && <span>{tr(p.location)}</span>}
      <span className="text-muted">{t("Year-end (MM–DD)","财年末 (月–日)")} {end}</span>
    </div>
    {report && <Stats ids={["revenue","net_income","free_cash_flow","eps_diluted"]} items={[[t("Revenue","营收"),money("revenue")],[t("Net income","净利润"),money("net_income")],
      [t("Free cash flow","自由现金流","Free cash flow"),money("free_cash_flow")],
      [t("Diluted EPS","稀释每股收益","Diluted EPS"),formatValue(Number.isFinite(eps)?eps:null,"USD/shares")]]}/>}
  </section>;
}

export function Industry({directory,entry}:{directory:Directory;entry:Entry}) {
  const t=useLabels(),tr=useTranslation();
  const language=useLanguage();
  const {profiles={},peerKeys=[]}=directory;
  const cik=entry[2],current=profiles[cik];
  const [group,setGroup]=useState(current?.sic||"all");
  const [sort,order]=useState(0);
  const [desc,reverse]=useState(true);
  const [query,search]=useState("");
  const [limit,more]=useState(20);
  const [year,restrict]=useState(false);
  const titles: Record<string,string>={
    revenue:t("Revenue","营收"),revenue_yoy:t("Revenue growth","营收增速"),gross_margin:t("Gross margin","毛利率"),
    operating_margin:t("Operating margin","营业利润率"),net_margin:t("Net margin","净利率"),fcf_margin:t("FCF margin","自由现金流率"),
    roe:tr("ROE"),roic:tr("ROIC"),net_debt_to_ebitda:t("Net debt / EBITDA","净债务 / EBITDA"),
    current_ratio:t("Current ratio","流动比率"),interest_coverage:t("Interest coverage","利息保障倍数"),free_cash_flow:t("Free cash flow","自由现金流"),
  };
  const industries=new Map<string,string>();
  const unique=new Set<string>();
  const peers=directory.entries.filter(([, ,id])=>{
    const p=profiles[id];
    if (p?.sic) industries.set(p.sic,p.industry||"");
    if (!p?.values || id===cik || unique.has(id) || (group!=="all" && p.sic!==group) || (year && current?.fy!==p.fy)) return false;
    unique.add(id);
    return true;
  });
  const value=(id:string,i:number)=>profiles[id]?.values?.[i]??null;
  const render=(n:number|null,i:number)=>formatValue(n,["revenue","free_cash_flow"].includes(peerKeys[i])?"USD":
    ["current_ratio","interest_coverage","net_debt_to_ebitda"].includes(peerKeys[i])?"x":"ratio");
  const rows=peers.filter(([ticker,name])=>(ticker+" "+name+" "+(aliases[ticker]??"")).toUpperCase().includes(query.trim().toUpperCase())).sort((a,b)=>{
    const x=value(a[2],sort),y=value(b[2],sort);
    return x==null?y==null?0:1:y==null?-1:(desc?y-x:x-y);
  });
  const stats=peerKeys.map((_,i)=>{
    const nums=peers.map(e=>value(e[2],i)).filter((n):n is number=>n!=null);
    const n=value(cik,i);
    return {n,mid:median(nums),count:nums.length,rank:n!=null && nums.length?nums.filter(v=>v<n).length/nums.length:null};
  });
  const b=directory.benchmarks;
  const [name,qname]=b?.mapping[entry[0]]??[];
  const industry=name && group===current?.sic?b?.groups[name]:undefined;
  const census=qname && group===current?.sic?b?.census[qname]:undefined;
  const millions=(n:number)=>Number.isFinite(n)?formatValue(n*1e6,"USD"):"—";
  function snapshot(title:string,period:string|undefined,url:string,label:string,items:[string,string][]){
    return <div className="rounded-xl border border-line bg-card p-4">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2 text-xs text-muted">
        <span><a className="font-medium text-ink hover:text-good" target="_blank" rel="noreferrer" href={url}>{title} ↗</a> · {period}</span>{tr(label)}</div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3">{items.map(([key,v],i)=><div key={key}>
        <dt className="text-xs text-muted"><Term label={key} id={(title==="Damodaran"?["firms","market_cap","revenue","operating_income","net_income","revenue_cagr_5y","net_income_cagr_5y","expected","age","wacc"]:["revenue","revenue_yoy","operating_margin","net_margin"])[i]}/></dt><dd className="num text-base font-semibold">{v}</dd></div>)}</dl>
    </div>;
  }
  const comparisonGroups=[
    [t("Profitability","盈利能力"),[2,3,4,5,6,7]],
    [t("Growth and cash flow","增长与现金流"),[0,1,11]],
    [t("Leverage and liquidity","杠杆与流动性"),[8,9,10]]
  ] as const;
  const total=(key:string)=>{
    const i=peerKeys.indexOf(key);
    const values=peers.map(e=>value(e[2],i)).filter((x):x is number=>x!==null);
    return values.length?formatValue(values.reduce((a,b)=>a+b,0),"USD"):"—";
  };
  return <div className="space-y-8">
    <p className="mb-3 text-sm">{t("Industry","行业")} · <span className="font-medium text-good">{industry?tr(name):group==="all"?t("All industries","全部行业"):tr(industries.get(group))}</span> <span className={hint}> {industry && census?t("(Damodaran classification, QFR equivalent ","（达摩达兰行业分类，对应美国季度财务报告分类为 ")+tr(qname)+t(")","）"):group==="all"?"":"(SIC "+group+")"}</span></p>
    <Module index={1} title={t("Industry overview","行业概况")} source="SEC · SIC · XBRL">
      <div className="grid gap-3 md:grid-cols-2">
        {industry?snapshot("Damodaran",b?.year,"https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html",name!,[
          [t("Number of firms","公司数量"),String(industry.firms??"—")],[t("Market cap","市值"),millions(industry.market_cap)],
          [t("Revenue","营收"),millions(industry.revenue)],[t("Operating income","营业利润"),millions(industry.operating_income)],
          [t("Net income","净利润"),millions(industry.net_income)],[t("Revenue 5Y CAGR","营收五年复合增速"),pct(industry.revenue_cagr_5y)],
          [t("Net income 5Y CAGR","净利润五年复合增速"),pct(industry.net_income_cagr_5y)],[t("Expected revenue growth (2Y)","预期两年营收增速"),pct(industry.expected_revenue_growth_2y)],
          [t("Average company age","平均公司年龄"),industry.avg_company_age?Math.round(industry.avg_company_age)+t(" years"," 年"):"—"],
          [tr("WACC"),pct(industry.wacc)]
        ]):<div className={panel}><h3 className="mb-3 text-sm font-medium">{t("SEC peer group","SEC 同行业")} · {peers.length}</h3>
          <Stats ids={["revenue","free_cash_flow"]} items={[[t("Revenue","营收"),total("revenue")],[t("Free cash flow","自由现金流"),total("free_cash_flow")]]}/>
          <p className={hint+" mt-2"}>{t("Sum of available peer values across the latest fiscal years.","各同行最新财年可用数据之和。")}</p></div>}
        {census?snapshot("Census QFR",b?.quarter,"https://www.census.gov/econ/qfr/",qname!,[
          [t("Net sales (TTM)","销售额 (TTM)"),millions(census.net_sales_ttm)],[t("Net sales YoY (latest quarter)","最近季度销售额同比"),pct(census.revenue_yoy_q)],
          [t("Operating margin (TTM)","营业利润率 (TTM)"),pct(census.operating_margin_ttm)],[t("Net margin (TTM)","净利率 (TTM)"),pct(census.net_margin_ttm)]
        ]):<div className={panel}><h3 className="mb-3 text-sm font-medium">{t("Peer medians","同行中位数")}</h3>
          <Stats ids={[1,2,3,4].filter(i=>!!stats[i]).map(i=>peerKeys[i])} items={[1,2,3,4].filter(i=>!!stats[i]).map(i=>[titles[peerKeys[i]],render(stats[i].mid,i)])}/></div>}
      </div>

    </Module>
    <Module index={2} title={t("Peer comparison","财务横向对比")} source="SEC XBRL">
      <div className="overflow-auto rounded-xl border border-line bg-card [&_td]:!px-3 [&_th]:!px-3"><table className="fs-data"><thead><tr>
        <th>{t("Metric","指标")}</th><th className="bg-good-soft font-semibold text-ink">{entry[0]}</th>{industry && <th>Damodaran</th>}{census && <th>QFR</th>}<th>{t("SIC median","SIC 中位数")}</th><th><Term id="firms" label="n"/></th><th><Term id="below" label={t("Below","低于")}/></th>
      </tr></thead><tbody>{comparisonGroups.map(([title,indices])=><Fragment key={indices[0]}>
        <tr><th className="bg-page !py-1 text-xs text-muted" colSpan={5+Number(!!industry)+Number(!!census)}>{title}</th></tr>
        {indices.map(i=>{
        if(!stats[i])return null;
        const {n,mid,count,rank}=stats[i];
        return <tr key={i}>
        <th><Term label={titles[peerKeys[i]]} id={peerKeys[i]}/></th><td className="bg-good-soft text-base font-semibold text-ink">{render(n,i)}</td>
        {industry && <td>{i===0?millions(industry.revenue):render(industry[peerKeys[i]]??null,i)}</td>}
        {census && <td>{i===0?millions(census.net_sales_ttm):render(census[peerKeys[i]+"_ttm"]??census[peerKeys[i]]??null,i)}</td>}
        <td>{render(mid,i)}</td><td>{count}</td><td>{pct(rank)}</td></tr>})}</Fragment>)}</tbody></table></div>
      <p className={hint}>{t("Company and SIC peers use annual reports. Industry sources use separate classifications and periods. Revenue in the industry columns is an aggregate.","公司与 SIC 同行使用年报；行业来源的分类与期间不同。行业营收为合计值。")}</p>
    </Module>
    <PeerSummary growthSample={peers.map(p=>profiles[p[2]]?.values?.[peerKeys.indexOf("revenue_yoy")]).filter((v):v is number=>v!=null&&Number.isFinite(v))} ticker={entry[0]} metrics={Object.fromEntries(peerKeys.map((key,i)=>[key,stats[i]]))} census={census||undefined}
      trend={industry||undefined} quarter={b?.quarter} year={b?.year} size={peers.length} sameYear={year}/>
    <Module index={3} title={t("Industry members","行业成员")+" · "+peers.length} source="SEC SIC">
    <section className={panel+" space-y-3"}>
      <label className={hint}>{t("SEC industry (SIC)","SEC 行业分类 (SIC)")}
        <select className={field} value={group} onChange={e=>{setGroup(e.target.value);search("");more(20);}}>
          <option value="all">{t("All industries","全部行业")}</option>
          {[...industries].sort(([a],[b])=>a.localeCompare(b)).map(([sic,label])=><option key={sic} value={sic}>{sic} · {tr(label)}</option>)}
        </select>
      </label>
      {current?.fy && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={year} onChange={e=>restrict(e.target.checked)}/> FY{current.fy} {t("only","同财年")}</label>}
      <p className={hint}>{t("Latest annual report per issuer. Medians exclude the selected company, duplicate share classes and missing values. The last column shows the share of peers below the selected company.",
        "每家公司使用最新年报。中位数不含本公司、重复股类和缺失值。末列为指标低于当前公司的同行占比。")}</p>
      </section>
    <section className={panel+" space-y-3"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">{t("Peer screener","同行筛选")} · {rows.length}</h3>
        <button className="text-sm text-good" onClick={()=>csv("FirmScope-"+group,[[t("Ticker","股票代码"),t("FY","财年"),...peerKeys.map(k=>titles[k]||k)],...rows.map(([sym,,id])=>[sym,profiles[id].fy!,...profiles[id].values!])])}>{t("Export CSV","导出 CSV")} ↓</button>
      </div>
      <input className={field} aria-label={t("Filter peers","筛选同行")} placeholder={t("Filter by ticker or name","输入代码或名称")} value={query} onChange={e=>{search(e.target.value);more(20);}}/>
      <div className="flex gap-2">
        <select aria-label={t("Rank by","排序指标")} value={sort} className={field} onChange={e=>order(Number(e.target.value))}>
          {peerKeys.map((key,i)=><option key={key} value={i}>{titles[key]}</option>)}
        </select>
        <MetricInfo id={peerKeys[sort]} label={titles[peerKeys[sort]]}/><button className="shrink-0 px-2 text-sm text-good" onClick={()=>reverse(!desc)}>{desc?t("High first ↓","降序 ↓"):t("Low first ↑","升序 ↑")}</button>
      </div>
      {rows.slice(0,limit).map(([ticker,name,id])=><a href={"#"+ticker} key={id} onClick={()=>window.scrollTo(0,0)}
        className="flex items-center gap-3 border-t border-line pt-3 text-sm">
        <span className="min-w-0 flex-1"><b className="text-good">{ticker}</b><span className="block truncate text-xs text-muted" title={name}>{companyName(ticker,name,language)}</span></span>
        <span className="text-xs text-muted">FY{profiles[id].fy}</span><strong className="num">{render(value(id,sort),sort)}</strong>
      </a>)}
      {limit<rows.length && <button className="w-full py-2 text-sm text-good" onClick={()=>more(limit+30)}>{t("Show more","显示更多")}</button>}
    </section>
    </Module>
  </div>;
}

export function useSaved(key:string) {
  const read=()=>{try{return localStorage.getItem(key)??"";}catch{return "";}};
  const [text,change]=useState(read);
  const [failed,fail]=useState(false);
  function save(s:string) {
    change(s);
    try { if(s) localStorage.setItem(key,s); else localStorage.removeItem(key); fail(false); }
    catch { fail(true); }
  }
  return {text,save,failed};
}

export function Notes({entry}:{entry:Entry}) {
  const t=useLabels();
  const {text,save,failed}=useSaved("firmscope.public.note."+entry[2]);
  return <section className={panel+" space-y-3"}>
    <h2 className="font-semibold">{entry[0]} · {t("Research notes","研究笔记")}</h2>
    <p className={hint}>{t("Saved in this browser for this issuer. Other sites under the same GitHub Pages origin may access browser storage. Avoid sensitive information. Export before clearing site data.",
      "笔记按公司保存在此浏览器。同源 GitHub Pages 网站可能访问此存储。请勿记录敏感信息，清除网站数据前请导出。")}</p>
    <textarea className={field+" min-h-64"} aria-label={t("Research notes","研究笔记")} value={text}
      placeholder={t("Thesis, risks, questions for the next filing…","投资逻辑、风险、下次财报需关注的问题…")} onChange={e=>save(e.target.value)}/>
    <div className="flex justify-between text-sm"><span role="status" className={failed?"text-bad":"text-muted"}>{failed?t("Storage unavailable. Export a copy.","保存失败，请导出。"):text?t("Saved on device","已保存在本机"):""}</span>
      <button className="text-good" onClick={()=>download(entry[0]+"-notes.txt",text)}>{t("Export notes","导出笔记")} ↓</button></div>
  </section>;
}
