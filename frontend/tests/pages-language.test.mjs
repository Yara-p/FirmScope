import test from "node:test";
import assert from "node:assert/strict";
import {fileURLToPath} from "node:url";
import {createServer} from "vite";
import {companyName,instrumentName} from "../src/i18n/public-data.ts";
import {businessProfile} from "../src/pages-business.ts";
import risks from "../src/i18n/risks.zh.json" with { type: "json" };

test("Switching languages localizes report content without changing XBRL tags",async()=>{
  const server=await createServer({
    root:fileURLToPath(new URL("../",import.meta.url)),configFile:false,
    server:{middlewareMode:true,watch:null,hmr:false},optimizeDeps:{noDiscovery:true}
  });
  try {
    const {translate}=await server.ssrLoadModule("/src/i18n/language.ts");
    const {annualSignals}=await server.ssrLoadModule("/src/pages-brief.tsx");
    const row=(metric_id,prior,now)=>({metric_id,cells:[{fiscal_year:2024,value:prior},{fiscal_year:2025,value:now}]});
    const signals=annualSignals({latest_fiscal_year:2025,financials:{rows:[row("revenue",100,120),row("net_income",12,12),row("operating_income",null,10)]}});
    assert.deepEqual(signals.map(s=>[s.id,Math.round(s.delta)]),[["revenue_yoy",20],["net_margin",-2]]);
    const {commonPeriods}=await server.ssrLoadModule("/src/components/MetricCard.tsx");
    const card={period_type:"FY",current:{fiscal_year:2026},yoy:{value:0,base_fiscal_year:2025},
      ttm:{value:0,period_end:"2026-09-30"},trend:[{fiscal_year:2022},{fiscal_year:2026}]};
    assert.deepEqual(commonPeriods([card,{...card,ttm:null},{period_type:"PRICE"}]),
      {year:2026,base:2025,end:"2026-09-30",trend:"FY2022–FY2026"});
    const mixed=commonPeriods([card,{...card,yoy:{value:0,base_fiscal_year:2024},ttm:{value:0,period_end:"2026-06-30"},trend:card.trend.slice().reverse()}]);
    assert.deepEqual(mixed,{year:2026,base:null,end:null,trend:null});
    for(const [source,zh] of [
      ["Intelligent Cloud","智能云"],["Software (System & Application)","系统与应用软件"],
      ["Services-Prepackaged Software","套装软件服务"],["FCF Yield","自由现金流收益率"],
      ["Terminal Growth","永续增长率"],["Operating Margin","营业利润率"],
    ]){
      assert.equal(translate(source,"zh"),zh);
      assert.equal(translate(source,"en"),source);
      assert.equal(translate(source,"mix"),source);
    }
    assert.equal(translate("公司画像","mix"),"公司画像");
    assert.equal(translate("公司画像","en"),"Company profile");
    for(const source of ["WeightedAverageNumberOfDilutedSharesOutstanding","GrossProfit","OperatingIncomeLoss"]){
      assert.equal(translate(source,"zh"),source);
    }
    for(const source of ["3 年前同期 Diluted EPS ≤ 0，增速无意义","未计算 revenue（FY2025）","已连续 2 个财年上升"]){
      assert.doesNotMatch(translate(source,"en"),/\p{Script=Han}/u);
    }
  }finally{await server.close();}
});

test("Issuer and bond labels retain identity and numeric terms",()=>{
  assert.equal(companyName("MSFT","MICROSOFT CORP","zh"),"微软");
  assert.equal(companyName("MSFT","MICROSOFT CORP","en"),"MICROSOFT CORP");
  assert.equal(companyName("XYZ","Block, Inc.","zh"),"Block, Inc.");
  const name="4.346% Notes due December 8, 2026";
  assert.equal(instrumentName(name,"zh"),"4.346% 票据 2026年12月8日到期");
  assert.equal(instrumentName(name,"mix"),name);
  assert.equal(instrumentName("2009 Issuance of $3.8 billion","zh"),"2009年发行 $38亿");
});

test("Translated risks pair Chinese text with original SEC headings",()=>{
  assert.ok(Object.keys(risks).length>0);
  for(const [en,zh] of Object.entries(risks)){
    assert.ok(en.trim());
    assert.match(zh,/\p{Script=Han}/u);
    assert.doesNotMatch(zh,/[▁�]/);
  }
});

test("Expandable rows use only matching filings in each language",()=>{
  const data={filings:[{form:"10-K",accession_number:"annual"},{form:"10-Q",accession_number:"quarter"}],
    narratives:{"10-K":{accession:"annual",topics:{intro:["Business."],customers:["We serve retail customers."]}},
                "10-Q":{accession:"quarter",topics:{sales:["Sales grew 5%."]}}}};
  for(const lang of ["en","zh","mix"]){
    const translations={"Business.":"业务概况。","We serve retail customers.":"我们为零售客户提供服务。","Sales grew 5%.":"销售额增长了 5%。"};
    const evidence=[{form:"10-K",accession:"annual",date:"2026-01-01",line:"We serve retail customers."}];
    const text=lang==="en"?"Retail buyers":"零售客户";
    const summary={rows:[{topic:"customers",id:1,text}],evidence};
    const brief=businessProfile(data,lang,summary,translations);
    assert.equal(brief.fields.length,1);
    assert.equal(brief.fields[0][1][0].text,text);
    assert.match(brief.fields[0][1][0].detail,lang==="en"?/We serve retail customers/:/零售客户/);
    assert.equal(brief.intro,undefined);
    assert.deepEqual(businessProfile(data,lang).fields,[]);
    data.filings[0].accession_number="replaced";
    assert.deepEqual(businessProfile(data,lang,summary).fields,[]);
    data.filings[0].accession_number="annual";
  }
  assert.equal(businessProfile(undefined,"en"),undefined);
});

test("A 10-Q can support a profile without guessing categories for uncovered fields",()=>{
  const data={filings:[{form:"10-Q",accession_number:"first-quarter"}],
    narratives:{"10-Q":{accession:"first-quarter",topics:{products:["We manufacture dental products."],
      services:["Our marketing team provides product education."],customers:["We serve patients."]}}}};
  const summary={rows:[{topic:"products",id:1,text:"Dental supplies"}],
    evidence:[{accession:"first-quarter",form:"10-Q",date:"2026-04-01",line:"We manufacture dental products."}]};
  const result=businessProfile(data,"en",summary);
  assert.equal(result.fields.length,1);
  assert.equal(result.fields[0][1][0].text,"Dental supplies");
  assert.match(result.fields[0][1][0].label,/^10-Q/);
  data.filings[0].accession_number="second-quarter";
  assert.equal(businessProfile(data,"en",summary),undefined);
});

test("A product tag on a channel disclosure never becomes a product or a fallback service",()=>{
  const line="We sell online through our website and third-party distributors.";
  const data={filings:[{form:"10-K",accession_number:"a"}],narratives:{"10-K":{accession:"a",
    topics:{products:[line],services:["We advertise our products."]}}}};
  const result=businessProfile(data,"en",{evidence:[{form:"10-K",accession:"a",line}],
    rows:[{topic:"channels",id:1,text:"Website and distributors"}]});
  assert.deepEqual(result.fields.map(([label])=>label),["Sales channels"]);
  assert.equal(result.fields[0][1][0].detail,line);
  assert.equal(result.strategy.length,0);
});
