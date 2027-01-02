import {definedMix} from "./pages-mix.ts";
import type { Summary, Topic } from "./pages-evidence";
import type { Primer, PrimerKey } from "./pages-primer";
import type { Filings } from "./pages-research";
import type { Translations } from "./pages-review";

type Topics=Record<string,string[]>;
export type Narratives=Partial<Record<"10-K"|"10-Q",{accession:string;notes?:import("./pages-financial-notes").FinancialNotes;topics:Topics;context?:{primer?:import("./pages-primer").Passage[];research?:import("./pages-insights").Reading;business:string[];discussion:string[];shares?:string[];regions?:Record<string,string>};riskDetails?:Record<string,string[]>;groups?:import("./pages-contributions").ContributionGroup[]}>>;

// Report retrieval tags are deliberately not display categories. Only validated
// model rows can become bullets. Original sentences live behind disclosure controls.
export function businessProfile(data:Filings|undefined,language:"en"|"zh"|"mix",summary?:Summary,
  translations:Translations={},translating=false,primer?:Primer){
  const zh=language!=="en";
  const local=(line:string)=>!zh?line:Object.hasOwn(translations,line)?translations[line]:undefined;
  function current(form:"10-K"|"10-Q"){
    const item=data?.narratives?.[form];
    if(item && item.accession===data?.filings.find(f=>f.form===form)?.accession_number)return item;
  }
  const annual=current("10-K"),quarter=current("10-Q");
  if(!annual&&!quarter)return;
  const groups=(annual?.groups??[]).map(group=>!zh?group:{...group,rows:group.rows.map((row,i)=>({
    ...row,name:local(row.name)??(group.axis==="product"?"类别":"分部")+" "+(i+1)
  }))});
  function wording(text:string,line:string){
    if(!zh)return text;
    text=text.replace(/^我们的/,"公司").replace(/^我们/,"公司").replace(/单位链接产品/g,"投连险产品")
      .replace(/核(?:电)?公用事业公司/g,"核电运营商").replace(/交易销售/g,"按次销售");
    // Dedicated describes commitment, not professional status.
    text=text.replace(/职业(?:与|及)业余高尔夫爱好者/g,"高尔夫爱好者");
    if(/(?:golf|clubs?|drivers?)/i.test(line)&&/球杆|球道木/.test(text))text=text.replace(/驱动器/g,"开球木杆");
    if(/dedicated golfers?/i.test(line))text=text.replace(/职业导向的?|专注的/g,"").replace(/专职高尔夫球手|专业高尔夫球手|专注型高尔夫球手|专业球手|职业球手|专业球员/g,"高尔夫爱好者");
    if(/gross gaming revenue/i.test(line))text=text.replace("博彩净收入","博彩毛收入");
    if(/net revenue/i.test(line))text=text.replace("净收入","净营收");
    return text.replace("制造与分销领导者","制造与分销企业").replace(/的?更换周期节奏/,"的装备更换周期").replace("迭代产品创新","推出新品")
      .replace("向教练提供教育激发需求","为教练提供产品培训带动销售")
      .replace("高杠杆率限制融资与反应能力","高杠杆限制融资和应变能力")
      .replace("新品引入或消费者偏好管理失败","新品未能适应消费偏好变化");
  }
  const mixEvidence=summary?.evidence??(annual?.context?.shares??[]).map(line=>({
    form:"10-K" as const,accession:annual!.accession,line,topic:"sales" as const,
    date:data?.filings.find(f=>f.form==="10-K")?.filing_date??""
  }));
  const defined=definedMix(mixEvidence,zh?"zh":"en",translations);
  const rows=(topic:Topic)=>(summary?.rows??[]).flatMap(row=>{
    const src=summary!.evidence[row.id-1];
    if((topic==="products"||topic==="services")&&defined.some(m=>m.id===row.id&&m.basis)
      &&summary!.rows.some(r=>r.topic===topic&&r.id!==row.id))return [];
    if(row.topic!==topic||!src||current(src.form)?.accession!==src.accession)return [];
    const citation=row.extraId?summary!.evidence[row.extraId-1]:src;
    if(!citation||current(citation.form)?.accession!==citation.accession)return [];
    const filing=data?.filings.find(f=>f.accession_number===citation.accession);
    const url=filing?.document||filing?.url;
    const detail=local(src.line)??(translating?"正在翻译申报内容":"请查阅申报文件中的原文。");
    const region=src.form==="10-K"?annual?.context?.regions?.[src.line]:undefined;
    const names:Record<string,string>={Africa:"非洲",Asia:"亚洲",Europe:"欧洲","North America":"北美","South America":"南美","Latin America":"拉丁美洲",India:"印度",Singapore:"新加坡",China:"中国","Hong Kong":"中国香港",Indonesia:"印度尼西亚",Malaysia:"马来西亚"};
    const scope=region&&(zh?names[region]:region);
    const text=wording(row.text,src.line);
    return [{...(row.implication?{implication:row.implication}:{}),text:scope&&!text.includes(scope)?scope+" · "+text:text,extra:row.extra?wording(row.extra,citation.line):undefined,original:src.line,detail:wording(detail,src.line),
      label:(filing?.reportedForm??citation.form)+" · "+citation.date,url:url?url+"#:~:text="+encodeURIComponent(citation.line):undefined}];
  });
  const offerings=[...rows("products"),...rows("services")].filter((item,i,list)=>
    !list.slice(0,i).some(other=>other.original===item.original||other.text===item.text));
  let model=rows("revenue_model").filter(r=>!/确认.*收入|收入确认|recogniz\w* (?:when|upon)|recorded (?:upon|when)/i.test(r.text));
  let intro: (typeof model)[number]|undefined=rows("intro")[0];
  // A digital subscription is one line of business for a hardware vendor.
  // Keep the cited device sale in the model when the summary only names fees.
  if(intro&&model.length&&/manufactur|designs? and sells?/i.test(intro.original)
    &&/销售|出售|\bsells?\b/i.test(intro.text)&&model.every(r=>/订阅|subscription/i.test(r.text)&&!/硬件|设备|devices?|hardware/i.test(r.text))){
    model=[intro,...model];
    intro=undefined;
  }
  if(!model.length&&intro&&/销售|收费|收取|赚取|\bsells?\b|\bcharges?\b/i.test(intro.text)){
    model=[intro];
    intro=undefined;
  }
  const primary=groups.find(g=>g.axis==="product")??groups[0];
  const leaders=primary?.rows.filter(r=>r.revenue>0).sort((a,b)=>b.revenue-a.revenue).slice(0,2)??[];
  const names=leaders.map(r=>r.name).join(zh?"、":" and ");
  const ready=names&&!leaders.some(r=>/^(?:分部|类别) \d+$/.test(r.name));
  if(ready&&summary?.rows.length&&annual){
    const source={original:annual.accession,detail:"",label:primary.end,url:data?.filings.find(d=>d.accession_number===annual.accession)?.document};
    if(!offerings.length&&primary.axis==="product")offerings.push({...source,text:names,extra:undefined});
    if(!model.length)model=[{...source,text:(zh?"按年报披露，收入最高的业务为":"The largest reported revenue lines are ")+names,extra:undefined}];
  }
  const sensitivity=ready&&leaders.length===2&&primary.sales>0?leaders.map(r=>({name:r.name,impact:.1*r.revenue/primary.sales})):undefined;
  const channels=rows("channels"),dependencies=rows("key_dependencies");
  // A distribution surface can be explicitly identified in a supplier disclosure.
  for(const dep of dependencies){
    const supplier=dep.original.match(/^(.{2,50}) supplies a significant portion of the (.+?) available for play across all our websites and apps\b/i);
    if(!supplier)continue;
    if(!channels.length)channels.push({...dep,text:zh?"通过自营网站与应用向玩家提供游戏。":"Players access games through the company's websites and apps.",extra:undefined});
    if(zh&&dep.text.includes(supplier[1])&&supplier[2]==="casino games")
      dep.text="线上赌场有相当一部分游戏由 "+supplier[1]+" 提供。";
  }
  // Items written from the full business section replace the excerpt answers part by part.
  const filing=data?.filings.find(f=>f.form==="10-K");
  const passages=annual?.context?.primer??[];
  type Row=(typeof model)[number]&{points?:[string,string][]};
  const read=(key:PrimerKey,fallback:Row[]=[]):Row[]=>{
    const items=primer?.[key];
    if(!items?.length||!filing)return fallback;
    return items.map(item=>{
      const source=passages[item.ids[0]-1]?.[1]??"";
      const document=filing.document||filing.url;
      // A short verbatim opening is enough for the browser to find the paragraph.
      const quote=source.split(" • ")[0].split(" ").slice(0,14).join(" ");
      const points:[string,string][]=[];
      if(item.effect)points.push([key==="strategy"?(zh?"怎么起作用":"How it should pay off"):(zh?"一旦出问题":"If it fails"),item.effect]);
      if(item.check)points.push([zh?"怎么验证":"How to check",item.check]);
      return {text:wording(item.title,source),extra:wording(item.detail,source),...(points.length?{points}:{}),original:key+item.title,detail:"",
        label:(filing.reportedForm??"10-K")+" · "+filing.filing_date,url:document?document+(quote?"#:~:text="+encodeURIComponent(quote):""):undefined};
    });
  };
  if(primer?.summary&&primer.model)intro={text:primer.summary,extra:undefined,original:"summary",detail:"",label:"",url:undefined};
  const fields=([
    [zh?"商业模型":"Business model",read("model",model)],
    [zh?"产品与服务":"Products and services",read("products",offerings)],
    [zh?"客户群体":"Customers",read("customers",rows("customers"))],
    [zh?"销售渠道":"Sales channels",read("channels",channels)],
    [zh?"竞争格局":"Competition",read("competition")],
    [zh?"关键依赖":"Key dependencies",read("dependencies",dependencies)]
  ] as [string,Row[]][]);
  const mix=(defined.length?defined:summary?.mix??[]).filter(m=>mixEvidence[m.id-1]?.accession===annual?.accession);
  const mixSource=mix.length?mixEvidence[mix[0].id-1]?.line:undefined;
  return {mix,mixSource,intro,sensitivity,fields:fields.filter(([,items])=>items.length),strategy:read("strategy",rows("growth_focus")),
    riskTitles:new Map(rows("risks").map(r=>[r.original,r.text])),groups,
    risks:annual?.topics.risks??quarter?.topics.risks,riskDetails:annual?.riskDetails,
    discussion:data?.annualChanged?[]:annual?.context?.discussion??[],hasQuarterText:!!quarter};
}
export type Brief=NonNullable<ReturnType<typeof businessProfile>>;
