import type { Cited, Profile } from "./lib/research";
import type { Filings } from "./pages-research";

type Topics=Record<string,string[]>;
export type Narratives=Partial<Record<"10-K"|"10-Q",{accession:string;topics:Topics;groups?:import("./pages-contributions").ContributionGroup[]}>>;

// Only label topics and product names explicitly mentioned in the underlying text.
const terms:[string,string][]=[
  ["Microsoft Cloud","微软云"],["Azure","Azure"],["Microsoft 365","Microsoft 365"],["Windows","Windows"],
  ["iPhone","iPhone"],["iPad","iPad"],["Mac","Mac"],["App Store","App Store"],["iCloud","iCloud"],
  ["CUDA","CUDA"],["GPU","GPU"],["Blackwell","Blackwell"],["Spectrum","Spectrum"],["broadband","宽带"],
  ["AWS","AWS"],["Prime","Prime"],["Google Cloud","谷歌云"],["YouTube","YouTube"],["Facebook","Facebook"],
  ["Instagram","Instagram"],["WhatsApp","WhatsApp"],["electric vehicles","电动汽车"],["energy storage","储能"],
  ["artificial intelligence","人工智能"],["cloud","云计算"],["data centers","数据中心"],["software","软件"],
  ["hardware","硬件"],["smartphones","智能手机"],["advertising","广告"],["subscriptions","订阅"],
  ["licensing","授权"],["manufacturing","制造"],["research and development","研发"],["insurance","保险"],
  ["retail","零售"],["distribution","分销"],["wholesale","批发"],["suppliers","供应商"],["supply chain","供应链"],
  ["capital expenditures","资本开支"],["sales","销售"],["revenue","营业收入"],["operating income","营业利润"],
  ["net income","净利润"],["gross margin","毛利率"],["customers","客户"],["products","产品"],["services","服务"],
].map(([en,zh])=>[en,zh] as [string,string]);

export function businessProfile(data:Filings|undefined,language:"en"|"zh"|"mix",summary?:Omit<Profile,"filing">){
  const zh=language!=="en";
  const topic=(form:"10-K"|"10-Q")=>{
    const doc=data?.filings.find(f=>f.form===form);
    const saved=data?.narratives?.[form];
    return doc && saved?.accession===doc.accession_number?saved?.topics:undefined;
  };
  const annual=topic("10-K")??{},quarter=topic("10-Q")??{};
  const saved=data?.narratives?.["10-K"];
  const valid=!!saved&&data?.filings.find(f=>f.form==="10-K")?.accession_number===saved.accession;
  const groups=valid?saved.groups??[]:[];
  if(!Object.keys(annual).length&&!Object.keys(quarter).length&&!groups.length)return;
  const keywords=(s:string)=>terms.filter(([en])=>new RegExp("\\b"+en+"\\b","i").test(s));
  const chips=(key:string):Cited[]=>keywords((annual[key]??[]).join(" ")).slice(0,6)
    .map(([en,cn])=>({text:zh?cn:en,citations:[]}));
  const group=(key:string,cn:string,q=false):Cited[]=>((q?quarter:annual)[key]??[]).map((line,i)=>{
    const words=line.split(" ");
    const lead=words.length>15?words.slice(0,14).join(" ")+"…":line;
    const tags=keywords(line).slice(0,2).map(pair=>pair[1]);
    const label=tags.join(" · ")||cn;
    const form=q?"10-Q · Item 2":key==="risks"?"10-K · Item 1A":key==="recognition"?"10-K · Item 8":"10-K · Item 1";
    return {text:zh?label+" · "+(i+1):lead, detail:form+(zh?" 英文原文 · ":" · ")+line,citations:[]};
  });
  const profile={
    tagline:{text:(zh&&annual.intro?"10-K 英文原文 · ":"")+(annual.intro?.[0]??""),citations:[]},
    products:chips("products"),services:chips("services"),
    revenue_model:group("revenue_model","收入来源"),customers:group("customers","客户构成"),
    channels:group("channels","销售渠道"),moat:group("moat","竞争优势"),
    growth_focus:group("growth_focus","发展方向"),key_dependencies:group("key_dependencies","关键依赖"),
    competitors:[],meta:{model:"SEC",citations_total:0,citations_verified:0}
  } satisfies Omit<Profile,"filing">;
  const editorial=valid&&!!summary;
  const excerpts=[
    {label:zh?"产品与服务":"Products and services",items:[...group("products","产品"),...group("services","服务")]},
    {label:zh?"10-Q · 营收":"10-Q · Sales",items:group("sales","营业收入",true)},
    {label:zh?"10-Q · 盈利":"10-Q · Earnings",items:group("earnings","盈利",true)},
    {label:zh?"10-Q · 经营情况":"10-Q · Operations",items:group("operations","经营情况",true)},
  ];
  const disclosures=[
    {label:zh?"业务概况":"Business overview",items:group("intro","业务概况")},
    {label:zh?"收入来源":"How the company earns revenue",items:group("revenue_model","收入来源")},
    {label:zh?"客户类型":"Customer groups",items:group("customers","客户类型")},
    {label:zh?"销售渠道":"Sales channels",items:group("channels","销售渠道")},
  ];
  const cards=[
    {label:zh?"主要风险":"Key risks",items:group("risks","风险因素")},
    {label:zh?"收入确认":"Revenue recognition",items:group("recognition","收入确认")},
    {label:zh?"竞争环境":"Competition",items:group("competition","竞争环境")},
  ];
  const evidence=[...(editorial?disclosures:[]),...excerpts].filter(section=>section.items.length);
  return {profile:editorial?summary:profile,evidence,cards,groups,editorial,risks:annual.risks};
}
