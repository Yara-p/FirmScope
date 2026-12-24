import type { Summary, Topic } from "./pages-evidence";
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

export function businessProfile(data:Filings|undefined,language:"en"|"zh"|"mix",summary?:Omit<Profile,"filing">,ai?:Summary){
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
  // Annual descriptions normally take precedence. New issuers may only have
  // a quarterly report. Use its own disclosures, dated to that source.
  const businessKeys=["intro","customers","products","services","revenue_model"];
  const hasAnnual=businessKeys.some(key=>annual[key]?.length);
  const hasQuarter=businessKeys.some(key=>quarter[key]?.length);
  const primary=!hasAnnual&&hasQuarter?quarter:annual;
  const other=primary===annual?quarter:annual;
  const origin=(key:string)=>primary[key]?.length?primary:other;
  const lines=(key:string)=>origin(key)[key]??[];
  const keywords=(s:string)=>terms.filter(([en])=>new RegExp("\\b"+en+"\\b","i").test(s));
  const chips=(key:string):Cited[]=>keywords(lines(key).join(" ")).filter(([term])=>!["products","services","sales","customers","revenue","suppliers"].includes(term)).slice(0,6)
    .map(([en,cn])=>({text:zh?cn:en,citations:[]}));
  const group=(key:string,cn:string,q=false):Cited[]=>(q?quarter[key]??[]:lines(key)).map((line,i)=>{
    const words=line.split(" ");
    const lead=words.length>15?words.slice(0,14).join(" ")+"…":line;
    const tags=keywords(line).slice(0,2).map(pair=>pair[1]);
    const label=tags.join(" · ")||cn;
    const form=q?"10-Q · Item 2":origin(key)===quarter?"10-Q":key==="risks"?"10-K · Item 1A":key==="recognition"?"10-K · Item 8":"10-K";
    return {text:zh?label+" · "+(i+1):lead, detail:form+(zh?" 英文原文 · ":" · ")+line,citations:[]};
  });
  const income=group("revenue_model","收入来源");
  const notes=group("recognition","收入确认");
  // Prefer explicit descriptions of what is sold and how the issuer is paid.
  // A customer benefit or a discussion of revenue risk is not a revenue source.
  const rated=[...income,...notes].flatMap((item,index)=>{
    const line=index<income.length?lines("revenue_model")[index]:lines("recognition")[index-income.length];
    if(/lost revenue|loss of revenue|revenue.generating areas|revenue growth|(?:impact|affect|reduce|decrease)\w* (?:our )?revenue|revenue target|going concern|do not recognize|(?:increase|decrease)[ds]? by|^if |(?:risk|uncertainty|could adversely|may negatively)\b/i.test(line))return [];
    const source=/\b(?:generate[ds]?|earn[sed]*|derive[ds]?)\b.{0,45}\brevenues?\b.{0,35}\b(?:by|from|through|on)\b|sources? of (?:our )?revenues?|revenues? (?:consist|come|arise|include|comprise|from|derive)|revenues? (?:is|are) (?:primarily|derived|generated)|interest income|business model/i.test(line);
    const method=/subscriptions?|royalties|rental income|advertising|franchis\w* fees?|commissions?|sales of|sale of|premiums?|fee.based|pay (?:an? |us)|licensing|usage.based/i.test(line);
    const score=(source?4:0)+(method?2:0);
    return score||index<income.length?[{item,score,line}]:[];
  }).sort((a,b)=>b.score-a.score);
  const model=rated.filter((x,i)=>rated.findIndex(y=>y.line===x.line)===i && (x.score>0||!rated[0].score)).slice(0,4).map(x=>x.item);
  const intro=lines("intro")[0]??lines("products")[0]??lines("services")[0]??rated[0]?.line;
  const profile={
    tagline:{text:(zh&&intro?"英文原文 · ":"")+(intro??""),citations:[]},
    products:chips("products"),services:chips("services"),
    revenue_model:model,customers:group("customers","客户构成"),
    channels:group("channels","销售渠道"),moat:group("moat","竞争优势"),
    growth_focus:group("growth_focus","发展方向"),key_dependencies:group("key_dependencies","关键依赖"),
    competitors:[],meta:{model:"SEC",citations_total:0,citations_verified:0}
  } satisfies Omit<Profile,"filing">;
  const editorial=valid&&!!summary;
  const offerings={label:zh?"产品与服务":"Products and services",items:[...group("products","产品").slice(0,3),...group("services","服务").slice(0,3)]};
  const excerpts=[
    {label:zh?"10-Q · 营收":"10-Q · Sales",items:group("sales","营业收入",true)},
    {label:zh?"10-Q · 盈利":"10-Q · Earnings",items:group("earnings","盈利",true)},
    {label:zh?"10-Q · 经营情况":"10-Q · Operations",items:group("operations","经营情况",true)},
  ];
  const disclosures=[
    {label:zh?"业务概况":"Business overview",items:group("intro","业务概况")},
    {label:zh?"收入来源":"How the company earns revenue",items:income.filter(x=>rated.some(y=>y.item===x))},
    {label:zh?"客户类型":"Customer groups",items:group("customers","客户类型")},
    {label:zh?"销售渠道":"Sales channels",items:group("channels","销售渠道")},
  ];
  const cards=[
    {label:zh?"主要风险":"Key risks",items:group("risks","风险因素")},
    {label:zh?"收入确认":"Revenue recognition",items:editorial?notes:notes.filter(x=>!model.includes(x))},
    {label:zh?"竞争环境":"Competition",items:group("competition","竞争环境")},
  ];
  const evidence=[...(editorial?[...disclosures,offerings]:[]),...excerpts].filter(section=>section.items.length);
  const selected=editorial?summary:profile;
  const fromAI=(topic:Topic):Cited[]=>(ai?.rows??[]).filter(row=>row.topic===topic).map(row=>{
    const source=ai!.evidence[row.id-1];
    return {text:"AI · "+row.text,detail:source.form+" · "+source.date+" · "+source.line,citations:[]};
  });
  const display={...selected};
  if(ai){
    const tagline=fromAI("intro")[0];
    if(tagline)display.tagline=tagline;
    for(const key of ["revenue_model","customers","channels","moat","growth_focus","key_dependencies"] as const){
      const rows=fromAI(key);
      if(rows.length)display[key]=rows;
    }
    for(const [index,key] of (["risks","recognition","competition"] as const).entries()){
      const rows=fromAI(key);
      if(rows.length)cards[index].items=rows;
    }
    const originals=[...disclosures,offerings,
      {label:zh?"主要风险":"Key risks",items:group("risks","风险因素")},
      {label:zh?"竞争优势":"Competitive advantages",items:group("moat","竞争优势")},
      {label:zh?"增长方向":"Growth priorities",items:group("growth_focus","增长方向")},
      {label:zh?"关键依赖":"Key dependencies",items:group("key_dependencies","关键依赖")},
      {label:zh?"竞争环境":"Competition",items:group("competition","竞争环境")},
      {label:zh?"收入确认":"Revenue recognition",items:notes}];
    const quarterly=excerpts.map((section,i)=>{
      const rows=fromAI((["sales","earnings","operations"] as const)[i]);
      return {...section,items:[...rows.map(row=>({...row,detail:row.text+" — "+row.detail})),
        ...section.items.filter(item=>!rows.some(row=>row.detail?.endsWith(item.detail?.split(" · ").at(-1)??"")))]};
    });
    evidence.splice(0,evidence.length,...[...originals,...quarterly].filter(section=>section.items.length));
  }
  const products=fromAI("products"),services=fromAI("services");
  const aiOfferings={label:offerings.label,items:[...(products.length?products:group("products","产品").slice(0,3)),
    ...(services.length?services:group("services","服务").slice(0,3))]};
  return {profile:display,evidence,cards,groups,editorial,
    offeringCard:ai?aiOfferings:editorial?undefined:offerings,risks:lines("risks"),hasDescription:!!display.tagline.text,
    hasAnnual,hasQuarter,hasQuarterText:!!Object.keys(quarter).length};
}
