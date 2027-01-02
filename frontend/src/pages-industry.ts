import {investorVoice} from "./pages-insights.ts";
import type {Directory,Filings,Profile} from "./pages-research";

// The Worker gathers the evidence itself. The browser only proves it is asking
// about the same annual report and the same industry code.
export function industryInput(data:Filings|undefined,sic?:string){
  const filing=data?.filings.find(f=>f.form==="10-K");
  const annual=data?.narratives?.["10-K"];
  if(!filing?.accession_number||annual?.accession!==filing.accession_number||!/^\d{3,4}$/.test(sic??""))return;
  return {task:"industry",accession:filing.accession_number,sic:sic!.padStart(4,"0")};
}

export const industryKeys=["growth","dependence","competition","barriers","position","watch"] as const;
export type IndustryKey=typeof industryKeys[number];
export type IndustryPoint={claim:string;why:string;refs:number[]};
export type IndustrySource={label:string;url:string};
export type IndustryView={overall:string;points:Partial<Record<IndustryKey,IndustryPoint>>;sources:IndustrySource[]};

function text(value:unknown,lang:string,limit:number):value is string{
  return typeof value==="string"&&value.trim().length>=8&&value.length<=limit&&
    // Figures come from the peer table and the benchmark files, never from prose.
    !/[\d%$￥％<>{}…\p{Cc}]|\.{3}|https?:|www\./iu.test(value)&&(lang==="zh")===/\p{Script=Han}/u.test(value)&&
    !(lang==="zh"&&/(?:[a-zA-Z]{2,} +){8}/.test(value));
}
export function validateIndustry(raw:unknown,lang:string,sources:IndustrySource[]):IndustryView|undefined{
  const value=(raw??{}) as {overall?:unknown;points?:Record<string,Partial<IndustryPoint>>};
  if(!text(value.overall,lang,lang==="zh"?220:420))return;
  const points:IndustryView["points"]={};
  for(const key of industryKeys){
    const {claim,why,refs}=value.points?.[key]??{};
    if(!text(claim,lang,lang==="zh"?120:240)||!text(why,lang,lang==="zh"?520:900)||!Array.isArray(refs))continue;
    const cited=[...new Set(refs)].filter(i=>Number.isInteger(i)&&!!sources[i]);
    if(cited.length)points[key]={claim:investorVoice(claim),why:investorVoice(why),refs:cited};
  }
  return Object.keys(points).length>=2?{overall:investorVoice(value.overall),points,sources}:undefined;
}

export type PeerStat={n:number|null;mid:number|null;count:number;low:number|null;high:number|null};
export type IndustryStats={size:number;growing:number;growthCount:number;pooled:number|null;top:number|null;topNames:string[];metrics:Record<string,PeerStat>};
const quantile=(sorted:number[],q:number)=>{
  if(!sorted.length)return null;
  const at=(sorted.length-1)*q,i=Math.floor(at);
  return sorted[i]+(sorted[Math.min(i+1,sorted.length-1)]-sorted[i])*(at-i);
};
// Same arithmetic in the browser and the Worker. Listed SEC filers only, one row per issuer.
export function industryStats(directory:Pick<Directory,"entries"|"profiles"|"peerKeys">,cik:string,member:(p:Profile)=>boolean):IndustryStats{
  const {profiles={},peerKeys=[]}=directory;
  const peers=Object.entries(profiles).filter(([id,p])=>id!==cik&&!!p.values&&member(p));
  const metrics:Record<string,PeerStat>={};
  for(const [i,key] of peerKeys.entries()){
    const values=peers.map(([,p])=>p.values![i]).filter((v):v is number=>v!=null&&Number.isFinite(v)).sort((a,b)=>a-b);
    metrics[key]={n:profiles[cik]?.values?.[i]??null,mid:quantile(values,.5),count:values.length,low:quantile(values,.25),high:quantile(values,.75)};
  }
  const growth=peerKeys.indexOf("revenue_yoy"),sales=peerKeys.indexOf("revenue");
  const grew=peers.map(([,p])=>p.values![growth]).filter((v):v is number=>v!=null);
  const ranked=[...peers,...(profiles[cik]?.values?[[cik,profiles[cik]] as const]:[])].map(([id,p])=>({id,v:p.values![sales]??0})).filter(r=>r.v>0).sort((a,b)=>b.v-a.v);
  const total=ranked.reduce((n,r)=>n+r.v,0);
  // Margin of the industry as one company. A median counts a start-up as much as a leader.
  const margin=peerKeys.indexOf("operating_margin");
  const pool=peers.flatMap(([,p])=>p.values![sales]!=null&&p.values![sales]!>0&&p.values![margin]!=null?[[p.values![sales]!,p.values![margin]!]]:[]);
  const pooled=pool.length>=3?pool.reduce((n,[s,m])=>n+s*m,0)/pool.reduce((n,[s])=>n+s,0):null;
  return {size:peers.length,pooled,growing:grew.filter(v=>v>0).length,growthCount:grew.length,metrics,
    top:ranked.length>=6?ranked.slice(0,3).reduce((n,r)=>n+r.v,0)/total:null,
    topNames:ranked.slice(0,3).map(r=>directory.entries.find(e=>e[2]===r.id)?.[0]??"").filter(Boolean)};
}

// Plain conclusions from the peer table. They stand alone when no analysis is available.
const limits={broad:.6,narrow:.4,concentrated:.6,leading:.35,thick:.15,thin:.05};
export function industryClaims(s:IndustryStats,en:boolean,ticker:string){
  const t=(a:string,b:string)=>en?a:b;
  const growth=s.metrics.revenue_yoy,margin=s.metrics.operating_margin;
  const breadth=s.growthCount>=3?s.growing/s.growthCount:null;
  const claims:Partial<Record<IndustryKey,string>>={};
  if(breadth!=null&&growth?.mid!=null)claims.growth=breadth>=limits.broad&&growth.mid>0?
      t("Demand is growing across the industry and most companies share in it.","行业需求在增长，多数公司都分到了增量。"):
    breadth<=limits.narrow||growth.mid<=0?t("Demand is soft. Most companies are fighting for share of a flat or shrinking market.","行业需求偏弱，多数公司在存量市场里争份额。"):
      t("Growth is uneven. Picking the right company matters more than picking the industry.","增长分化明显，选对公司比选对行业更重要。");
  if(s.top!=null)claims.competition=s.top>=limits.concentrated?
      t("A few large companies hold most of the sales, so smaller rivals have little say over price.","收入集中在少数巨头手里，小公司很难左右价格。"):
    s.top>=limits.leading?t("The leaders have scale, but nobody controls the market.","头部有规模优势，但还没有谁能主导市场。"):
      t("The industry is fragmented, so companies win on product and price rather than size.","行业很分散，胜负更多取决于产品和价格，而不是规模。");
  if(margin?.mid!=null&&margin.count>=3)claims.barriers=s.pooled!=null&&s.pooled>=limits.thick&&margin.mid<limits.thin?
      t("Most of the profit goes to the large companies. Small ones struggle to earn any, so scale itself is a barrier.","利润大多被大公司赚走，小公司很难赚到钱，规模本身就是壁垒。"):
    margin.mid>=limits.thick?
      t("The typical company keeps a healthy margin, which suggests newcomers find it hard to undercut it.","典型公司能留住较厚的利润，说明新进入者不容易靠低价抢走生意。"):
    margin.mid>=limits.thin?t("Margins are moderate. Protection exists for some companies, not for the industry as a whole.","利润率中等，壁垒属于个别公司，不属于整个行业。"):
      t("Margins are thin. Most companies have little protection against price competition.","利润很薄，多数公司挡不住价格竞争。");
  const wins:string[]=[],losses:string[]=[];
  const names:Record<string,[string,string]>={revenue_yoy:["growth","增长"],operating_margin:["profitability","盈利能力"],fcf_margin:["cash generation","现金回收"],net_debt_to_ebitda:["debt load","负债压力"]};
  for(const [key,[a,b]] of Object.entries(names)){
    const m=s.metrics[key];
    if(!m||m.n==null||m.mid==null||m.count<3||m.n===m.mid)continue;
    // Net cash on both sides leaves no debt burden to compare.
    if(key==="net_debt_to_ebitda"&&m.n<=0&&m.mid<=0)continue;
    ((m.n>m.mid)!==(key==="net_debt_to_ebitda")?wins:losses).push(t(a,b));
  }
  const list=(x:string[])=>x.join(t(", ","、"));
  if(wins.length+losses.length>=2)claims.position=!losses.length?t(ticker+" is ahead of the typical peer on "+list(wins)+".",ticker+" 强于行业典型水平，优势在"+list(wins)+"。"):
    !wins.length?t(ticker+" trails the typical peer on "+list(losses)+".",ticker+" 弱于行业典型水平，短板在"+list(losses)+"。"):
      t(ticker+" is stronger on "+list(wins)+" but weaker on "+list(losses)+" than the typical peer.",ticker+" 相比行业有长有短：强在"+list(wins)+"，弱在"+list(losses)+"。");
  return claims;
}
