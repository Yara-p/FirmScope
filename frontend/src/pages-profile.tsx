import { useState } from "react";
import type { Directory, Entry, Profile, Report } from "./pages-research";
import { formatValue } from "./lib/format";
import { amount, csv, download, field, hint, panel, pct, Stats, useLabels } from "./pages-common";
import { median } from "./pages-models";

export function Overview({profile:p,report}:{profile?:Profile;report?:Report}) {
  const t=useLabels();
  const end=p?.end?.length===4 ? p.end.slice(0,2)+"–"+p.end.slice(2):"—";
  const eps=amount(report,"eps_diluted");
  const money=(key:string)=>Number.isFinite(amount(report,key))?formatValue(amount(report,key),"USD"):"—";
  return <section className={panel+" mb-4 space-y-3"}>
    <div className="flex flex-wrap justify-between gap-2">
      <h2 className="font-semibold">{t("Company profile","公司概况")}</h2>
      <span className="text-sm text-muted">{p?.exchange}</span>
    </div>
    <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
      {p?.sic && <span>{p.industry} <span className="text-muted">· SIC {p.sic}</span></span>}
      {p?.location && <span>{p.location}</span>}
      <span className="text-muted">{t("Year-end (MM–DD)","财年末 (月–日)")} {end}</span>
    </div>
    {report && <Stats items={[[t("Revenue","营收"),money("revenue")],[t("Net income","净利润"),money("net_income")],
      [t("Free cash flow","自由现金流","Free cash flow"),money("free_cash_flow")],
      [t("Diluted EPS","稀释每股收益","Diluted EPS"),formatValue(Number.isFinite(eps)?eps:null,"USD/shares")]]}/>}
  </section>;
}

export function Industry({directory,entry}:{directory:Directory;entry:Entry}) {
  const t=useLabels();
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
    roe:"ROE",roic:"ROIC",net_debt_to_ebitda:t("Net debt / EBITDA","净债务 / EBITDA"),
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
  const rows=peers.filter(([ticker,name])=>(ticker+" "+name).toUpperCase().includes(query.trim().toUpperCase())).sort((a,b)=>{
    const x=value(a[2],sort),y=value(b[2],sort);
    return x==null?y==null?0:1:y==null?-1:(desc?y-x:x-y);
  });
  const stats=peerKeys.map((_,i)=>{
    const nums=peers.map(e=>value(e[2],i)).filter((n):n is number=>n!=null);
    const n=value(cik,i);
    return {n,mid:median(nums),count:nums.length,rank:n!=null && nums.length?nums.filter(v=>v<n).length/nums.length:null};
  });
  return <div className="space-y-4">
    <section className={panel+" space-y-3"}>
      <h2 className="font-semibold">{t("Industry profile","行业概况")} · {peers.length} {t("peers","家对比企业")}</h2>
      <label className={hint}>{t("SEC industry (SIC)","SEC 行业分类 (SIC)")}
        <select className={field} value={group} onChange={e=>{setGroup(e.target.value);search("");more(20);}}>
          <option value="all">{t("All industries","全部行业")}</option>
          {[...industries].sort(([a],[b])=>a.localeCompare(b)).map(([sic,label])=><option key={sic} value={sic}>{sic} · {label}</option>)}
        </select>
      </label>
      {current?.fy && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={year} onChange={e=>restrict(e.target.checked)}/> FY{current.fy} {t("only","同财年")}</label>}
      <p className={hint}>{t("Latest annual report per issuer. Medians exclude the selected company, duplicate share classes and missing values. The last column shows the share of peers below the selected company.",
        "每家公司使用最新年报。中位数不含本公司、重复股类和缺失值。末列为指标低于当前公司的同行占比。")}</p>
      <div className="overflow-auto"><table className="fs-data"><thead><tr>
        <th>{t("Metric","指标")}</th><th>{entry[0]}</th><th>{t("Median","中位数")}</th><th>n</th><th>{t("Below","低于")}</th>
      </tr></thead><tbody>{stats.map(({n,mid,count,rank},i)=><tr key={i}>
        <th>{titles[peerKeys[i]]}</th><td className="font-semibold text-good">{render(n,i)}</td>
        <td>{render(mid,i)}</td><td>{count}</td><td>{pct(rank)}</td></tr>)}</tbody></table></div>
    </section>
    <section className={panel+" space-y-3"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">{t("Peer screener","同行筛选")} · {rows.length}</h3>
        <button className="text-sm text-good" onClick={()=>csv("FirmScope-"+group,[["Ticker","FY",...peerKeys],...rows.map(([sym,,id])=>[sym,profiles[id].fy!,...profiles[id].values!])])}>{t("Export CSV","导出 CSV")} ↓</button>
      </div>
      <input className={field} aria-label={t("Filter peers","筛选同行")} placeholder={t("Filter by ticker or name","输入代码或名称")} value={query} onChange={e=>{search(e.target.value);more(20);}}/>
      <div className="flex gap-2">
        <select aria-label={t("Rank by","排序指标")} value={sort} className={field} onChange={e=>order(Number(e.target.value))}>
          {peerKeys.map((key,i)=><option key={key} value={i}>{titles[key]}</option>)}
        </select>
        <button className="shrink-0 px-2 text-sm text-good" onClick={()=>reverse(!desc)}>{desc?t("High first ↓","降序 ↓"):t("Low first ↑","升序 ↑")}</button>
      </div>
      {rows.slice(0,limit).map(([ticker,name,id])=><a href={"#"+ticker} key={id} onClick={()=>window.scrollTo(0,0)}
        className="flex items-center gap-3 border-t border-line pt-3 text-sm">
        <span className="min-w-0 flex-1"><b className="text-good">{ticker}</b><span className="block truncate text-xs text-muted">{name}</span></span>
        <span className="text-xs text-muted">FY{profiles[id].fy}</span><strong className="num">{render(value(id,sort),sort)}</strong>
      </a>)}
      {limit<rows.length && <button className="w-full py-2 text-sm text-good" onClick={()=>more(limit+30)}>{t("Show more","显示更多")}</button>}
    </section>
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
