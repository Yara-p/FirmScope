import test from "node:test";
import assert from "node:assert/strict";
import {compactRows} from "../../deploy/worker/generation.mjs";
import {extractDocument,exhibitLinks,latestDocuments,refreshFilings} from "../../deploy/worker/filings.mjs";
import {annualSegments,cashBridge} from "../../deploy/worker/segments.mjs";
import {ProfileCache} from "../../deploy/worker/index.mjs";
import {withFilings,selectEvidence,validatedRows,fingerprint} from "../src/pages-evidence.ts";
import {definedMix,productShares,addsDetail} from "../src/pages-mix.ts";
import {validateReview} from "../src/pages-review.ts";
import {known} from "../src/pages-translations.ts";

const cik="0000000001",acc="0000000001-26-000003";
const recent={form:["20-F","10-Q","10-K"],filingDate:["2026-04-07","2025-11-03","2025-04-01"],
  primaryDocument:["filing.htm","interim.htm","prior.htm"],accessionNumber:[acc,"0000000001-25-000008","0000000001-25-000001"]};
const html="<p>Item 4. Information on the Company</p><p>We manufacture silicon wafers and sell them to semiconductor companies.</p><p>Item 5.</p>";
const env={readSEC:async(url,json)=>json?{cik:1,filings:{recent}}:html};
test("Unindexed company uses its latest annual filing and calls the model once per fingerprint",async()=>{
  const store=new Map();let calls=0;
  const obj=new ProfileCache({storage:{get:k=>store.get(k),put:(k,v)=>store.set(k,v),delete:k=>store.delete(k)}},{
    ...env,GENERATIONS:{limit:async()=>({success:true})},AI:{run:async()=>{calls++;return {response:{intro:[
      {id:1,quote:"We manufacture silicon wafers and sell",text:"The company manufactures silicon wafers."}]}};}}});
  obj.loadReport=async()=>undefined;
  const get=path=>obj.fetch(new Request("https://example.com/"+path));
  const update=await (await get("v3/"+cik+"/filings")).json();
  assert.equal(update.filings.length,1);
  assert.equal(update.filings[0].reportedForm,"20-F");
  const evidence=selectEvidence(withFilings(undefined,update));
  assert.equal(evidence[0].accession,acc);
  const path="v1/"+cik+"/en/"+await fingerprint(evidence);
  assert.equal((await (await get(path)).json()).rows[0].text,"The company manufactures silicon wafers.");
  assert.equal((await get(path)).status,200);
  assert.equal(calls,1);
});

test("New filing replaces older passages and detail even when its body is unavailable",async()=>{
  const prior={filings:[latestDocuments(cik,{...recent,form:["other","other","10-K"]})[0]],detail:{risks:["Old risk"]},
    narratives:{"10-K":{accession:recent.accessionNumber[2],topics:{intro:["Old company description."]}}}};
  const update=await refreshFilings({readSEC:async(url,json)=>{if(json)return env.readSEC(url,json);throw Error();}},cik,prior);
  const visible=withFilings(prior,update);
  assert.ok(visible.incomplete);
  assert.equal(visible.detail,undefined);
  assert.deepEqual(selectEvidence(visible),[]);
  assert.equal(latestDocuments(cik,{...recent,primaryDocument:["../wrong.htm","bad/filing.htm","bad.pdf"]}).length,0);
});

const evidence=line=>[{line,topic:"products",form:"10-K",accession:acc,date:"2026-02-01"}];
test("Product mix keeps estimates and bounds, including without a model label",()=>{
  const source=evidence("Consumable products, including filters, represented nearly 40% of net sales in 2025 and durable goods, including appliances, represented over 60% of net sales in 2025.");
  const rows=definedMix(source,"zh",{filters:"滤芯",appliances:"家电"});
  assert.deepEqual(rows.map(x=>[x.value,x.qualifier,x.examples]),[[40,"near","滤芯"],[60,"over","家电"]]);
  assert.equal(productShares([{...rows[0],value:98}],source,"zh")[0].value,40);
  const bad=evidence("U.S. operations comprised 86% and 83% of net sales and operating income in 2025.");
  assert.deepEqual(productShares(rows,bad,"zh"),[]);
});

test("Ordered shares retain their denominator and are not rescaled",()=>{
  const line="In 2025, the 3-nanometer, 5-nanometer and 7-nanometer revenues represented 24%, 36% and 14% of total wafer revenue, respectively.";
  const rows=definedMix(evidence(line),"zh",known);
  assert.deepEqual(rows.map(x=>x.value),[24,36,14]);
  assert.equal(rows[0].basis,"晶圆收入");
  assert.deepEqual(definedMix(evidence(line.replace("36% and ","")),"en"),[]);
  assert.deepEqual(definedMix(evidence(line.replace("2025","2023")),"en"),[]);
});

test("Suppress paraphrases and unsupported numbers in disclosures",()=>{
  const text="Branded retail stores.",row={id:1,topic:"channels",text};
  const read=extra=>validatedRows([{...row,extra}],evidence("We sell products through 75 branded retail stores."),"en")[0].extra;
  // Long English sentences share most letter pairs without repeating each other.
  assert.equal(addsDetail("Foundries manufacture semiconductor wafers using specific fabrication equipment. Independent subcontractors handle assembly, testing, and packaging.",
    "Subcontractor failures or yield issues reduce available product quantity. Delays in delivery schedules postpone revenue recognition and increase operational costs."),true);
  assert.equal(addsDetail(text,"Branded retail stores!"),false);
  assert.equal(read("The brand has retail stores."),undefined);
  assert.equal(read("It operates 94 locations."),undefined);
  assert.equal(read("It operates 75 locations."),"It operates 75 locations.");
});

test("Corporate nonsegment row reconciles revenue including a negative profit",()=>{
  let raw='<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>';
  for(const [id,member,sales,profit] of [["all","",100,10],["a","ex:ToolsMember",88,12],["b","us-gaap:CorporateNonSegmentMember",12,-2]]){
    const axis=id==="b"?"srt:ConsolidationItemsAxis":"us-gaap:StatementBusinessSegmentsAxis";
    const dim=member?'<xbrldi:explicitMember dimension="'+axis+'">'+member+'</xbrldi:explicitMember>':"";
    raw+='<xbrli:context id="'+id+'"><xbrli:identifier>1</xbrli:identifier>'+dim+'<xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:context>';
    for(const [name,n] of [["Revenues",sales],["OperatingIncomeLoss",profit]])
      raw+='<ix:nonFraction name="us-gaap:'+name+'" unitRef="usd" contextRef="'+id+'" '+(n<0?'sign="-"':'')+'>'+Math.abs(n)+'</ix:nonFraction>';
  }
  const parse=src=>annualSegments(src,cik,{filing_date:"2026-02-01"});
  assert.deepEqual(parse(raw)[0].rows.map(x=>x.profit),[12,-2]);
  assert.deepEqual(parse(raw.replace("CorporateNonSegmentMember","OperatingSegmentsMember")),[]);
  assert.deepEqual(parse(raw.replace("iso4217:USD","iso4217:EUR")),[]);
});

test("Foreign annual reports preserve the reported currency and avoid counting product subtotals twice",()=>{
  let raw='<xbrli:unit id="br"><xbrli:measure>iso4217:BRL</xbrli:measure></xbrli:unit>';
  let table="";
  for(const [member,n] of [["",100],["Goods",10],["Other",5],["Products",15],["Services",85]]){
    const id=member||"company";
    const dim=member?'<xbrldi:explicitMember dimension="ifrs-full:ProductsAndServicesAxis">ex:'+member+'Member</xbrldi:explicitMember>':"";
    raw+='<xbrli:context id="'+id+'"><xbrli:identifier>1</xbrli:identifier>'+dim+'<xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:context>';
    table+='<ix:nonFraction name="ifrs-full:Revenue" unitRef="br" contextRef="'+id+'">'+n+'</ix:nonFraction>';
  }
  const [group]=annualSegments(raw+"<table>"+table+"</table>",cik,{filing_date:"2026-03-08",reportedForm:"20-F"});
  assert.equal(group.currency,"BRL");
  assert.deepEqual(group.rows.map(r=>r.revenue),[15,85]);
});

test("A transaction is not a service and a bare brand is not a company overview",()=>{
  const rows=validatedRows([{topic:"services",id:1,text:"TIS 交易"},{topic:"intro",id:1,text:"Vivo 品牌"}],evidence("The objective of the TIS Transaction was to expand the portfolio of services."),"zh");
  assert.deepEqual(rows,[]);
  assert.deepEqual(definedMix(evidence("These services accounted for 40% of total revenues in 2025."),"en"),[]);
});

test("Live-only profile uses a commercial description ahead of recognition policy and computes the sales impact",async()=>{
  const {businessProfile}=await import("../src/pages-business.ts");
  const {reviewInput,validateReview}=await import("../src/pages-review.ts");
  const filings=[{form:"10-K",reportedForm:"20-F",accession_number:acc}];
  const groups=[{axis:"product",sales:100,rows:[{name:"A",revenue:80},{name:"B",revenue:20}]}];
  const data={filings,narratives:{"10-K":{accession:acc,topics:{},groups}}};
  const lines=evidence("The company sells energy and records revenue on delivery.");
  const brief=businessProfile(data,"en",{evidence:lines,rows:[
    {topic:"intro",id:1,text:"The company sells energy."},{topic:"revenue_model",id:1,text:"Revenue is recorded upon delivery."}]});
  assert.equal(brief.fields[0][0],"Business model");
  assert.equal(brief.fields[0][1][0].text,"The company sells energy.");
  assert.deepEqual(brief.sensitivity.map(r=>r.impact),[.08,.02]);
  assert.equal(reviewInput(data,lines).profileOnly,true);
  assert.ok(validateReview({overall:"Check product revenue and volumes."},"en",true));
  assert.equal(validateReview({overall:"Sales went up 12%."},"en",true),undefined);
});

test("Restricted cash is subtracted only with same-date undimensioned USD figures",()=>{
  const period="2025-12-31";
  const html='<xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>'+
    '<xbrli:context id="c"><xbrli:identifier>1</xbrli:identifier><xbrli:instant>'+period+'</xbrli:instant></xbrli:context>'+
    '<ix:nonFraction unitRef="u" contextRef="c" scale="3" name="us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents">50,088</ix:nonFraction>';
  const restricted='<ix:nonFraction unitRef="u" contextRef="c" scale="6" name="us-gaap:RestrictedCashAndCashEquivalents">1.4</ix:nonFraction>';
  assert.deepEqual(cashBridge(html+restricted,cik,period),{period,combined:50088000,restricted:1400000});
  assert.equal(cashBridge(html,cik,period),undefined);
  assert.equal(cashBridge(html+restricted,cik,"2024-12-31"),undefined);
  assert.equal(cashBridge(html+restricted+restricted.replace("1.4","2.4"),cik,period),undefined);
});

test("20-F inline statements and 40-F narrative stay in the original accession",()=>{
  const base="https://www.sec.gov/Archives/edgar/data/1/000000000126000003/";
  const doc={document:base+"cover.htm"};
  const entry=(form,file)=>'<tr><td>'+form+'</td><td><a href="'+file+'">Document</a></td></tr>';
  const bundle=entry("EX-15.2 iXBRL","/ix?doc="+new URL(base).pathname+"accounts.htm")
    +entry("EX-99.1",new URL(base).pathname+"annual.htm")
    +entry("EX-99.2 iXBRL","/Archives/edgar/data/1/another/invalid.htm");
  assert.deepEqual(exhibitLinks(bundle,doc),[base+"accounts.htm"]);
  assert.deepEqual(exhibitLinks(bundle,doc,true),[base+"annual.htm"]);
});

test("External sales reconcile without gross affiliate revenue or a second copy of the subtotal",()=>{
  let src='<xbrli:unit id="cad"><xbrli:measure>iso4217:CAD</xbrli:measure></xbrli:unit>';
  for(const [name,amount] of [["",100],["ex:FuelMember",70],["ex:OtherMember",30],["ex:InvesteeMember",42],["ifrs-full:ReportableSegmentsMember",100]]){
    const id=name||"company";
    const axes=name?'<xbrldi:explicitMember dimension="ifrs-full:SegmentsAxis">'+name+'</xbrldi:explicitMember><xbrldi:explicitMember dimension="ifrs-full:SegmentConsolidationItemsAxis">ifrs-full:OperatingSegmentsMember</xbrldi:explicitMember>':"";
    src+='<xbrli:context id="'+id+'"><xbrli:identifier>1</xbrli:identifier>'+axes+'<xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:context>';
    const field=!name||name==="ex:InvesteeMember"?"Revenue":"RevenueFromContractsWithCustomers";
    src+='<ix:nonFraction name="ifrs-full:'+field+'" unitRef="cad" contextRef="'+id+'">'+amount+'</ix:nonFraction>';
  }
  const read=s=>annualSegments(s,cik,{reportedForm:"40-F",filing_date:"2026-03-18"});
  assert.deepEqual(read(src)[0].rows.map(r=>r.revenue),[70,30]);
  assert.deepEqual(read(src.replace(">70<",">80<")),[]);
});

test("Compact profile separates direct buyers, endorsements and affiliates and strips inline citations",()=>{
  const src=["Example’s core business relies on utility customers in 54 countries.",
    "We sell fuel products to nuclear utilities in 16 countries.",
    "A brand ambassador represents our dedicated golfers.",
    "We derive revenue from subscriptions and transactional sales."].flatMap(evidence);
  const rows=compactRows({response:{
    customers:{id:1,quote:"Example’s core business relies on utility",text:"客户遍布 54 个国家。"},
    revenue_model:{id:4,quote:"We derive revenue from subscriptions and",text:"通过订阅和按次销售获得收入。，source:We derive revenue"}
  }},src,"zh");
  assert.deepEqual(rows.map(r=>r.id),[4,2]);
  assert.equal(rows[0].text,"通过订阅和按次销售获得收入。");
  assert.match(rows[1].text,/16 个国家/);
  assert.deepEqual(validatedRows([{topic:"customers",id:3,text:"职业高尔夫球手"}],src,"zh"),[]);
});

test("Premium collections and fees need explicit supporting passages",()=>{
  const src=["Our businesses receive premiums and pay claims in local currencies.",
    "For some funds, fee income is linked to the market value of funds under management."].flatMap(evidence);
  const rows=compactRows({response:{}},src,"zh");
  assert.deepEqual(rows.map(r=>r.id),[1,2]);
  assert.deepEqual(compactRows({response:{}},src.slice(1),"zh"),[]);
});

test("A filing-only review retries invalid prose once and caches the validated result",async()=>{
  const store=new Map();
  let calls=0;
  const obj=new ProfileCache({storage:{get:k=>store.get(k),put:(k,v)=>store.set(k,v),delete:k=>store.delete(k)}},{
    GENERATIONS:{limit:async()=>({success:true})},AI:{run:async()=>({response:{overall:++calls===1?"Revenue rose by 40%.":"Compare the volume of fuel sold and its realized price."}})}
  });
  const line="We sell fuel to industrial customers under supply contracts.";
  obj.loadReport=async()=>({filings:[{form:"10-K",filing_date:"2026-02-01",accession_number:acc}],
    narratives:{"10-K":{accession:acc,topics:{intro:[line]},context:{business:[line]}}}});
  const hash=await fingerprint({profileOnly:true,passages:[line]});
  const get=()=>obj.fetch(new Request("https://example.com/v2/"+cik+"/en/"+hash+"/review"));
  assert.equal((await get()).status,200);
  assert.match((await (await get()).json()).review.overall,/volume of fuel/);
  assert.equal(calls,2);
  const entry=store.get("review:en");
  entry.review.overall="Insurance revenue is driven by claims. Check insurance revenue by region.";
  assert.equal((await (await get()).json()).review.overall,"Check insurance revenue by region.");
  assert.equal(calls,2);
});

test("A regional distribution initiative keeps its geography without affecting other disclosures",()=>{
  const bullet="–Expansion of bancassurance distribution through regional banks and agents.";
  const unrelated="–Expansion of distribution through online platforms and new partners.";
  const contents=["Item 4. Information on the Company","Africa","Demand drivers","–Limited penetration.",
    "Our platform to execute",bullet,"India","Market background",unrelated,"Item 5."];
  const item=extractDocument(contents.map(s=>"<p>"+s+"</p>").join(""),{reportedForm:"20-F",form:"10-K",accession_number:acc});
  assert.deepEqual(item.context.regions,{[bullet]:"Africa"});
});

test("An insurer's loss ratio is not a measure of revenue growth",()=>{
  const overall="保险收入增长可通过赔付比例衡量。下一期应分别比较各市场的保险收入及资管费变化。";
  assert.equal(validateReview({overall},"zh",true).overall,"下一期应分别比较各市场的保险收入及资管费变化。");
});
