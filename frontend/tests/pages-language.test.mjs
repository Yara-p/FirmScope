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
    const {profile,evidence}=businessProfile(data,lang);
    assert.match(profile.customers[0].detail,/We serve retail customers/);
    assert.match(evidence[0].items[0].detail,/Sales grew 5%/);
    assert.equal(profile.channels.length,0);
    if(lang!=="en")assert.match(profile.customers[0].text,/客户/);
  }
  data.filings[0].accession_number="replaced";
  assert.equal(businessProfile(data,"en").profile.customers.length,0);
  assert.equal(businessProfile(undefined,"en"),undefined);
});


test("An unfeatured issuer exposes products, customers and its own quarterly source",()=>{
  const data={filings:[{form:"10-Q",accession_number:"first-quarter"}],
    narratives:{"10-Q":{accession:"first-quarter",topics:{
      intro:["We operate a network of clinics."],products:["We manufacture dental products."],
      services:["We deliver dental services."],customers:["We serve patients."],risks:["We may lose key staff."]}}}};
  const result=businessProfile(data,"en");
  assert.equal(result.profile.tagline.text,"We operate a network of clinics.");
  assert.equal(result.offeringCard.items.length,2);
  assert.match(result.profile.customers[0].detail,/^10-Q/);
  assert.match(result.cards[0].items[0].detail,/^10-Q/);
  data.filings[0].accession_number="second-quarter";
  assert.equal(businessProfile(data,"en"),undefined);
});


test("Revenue model prefers how the issuer earns money over customer benefits",()=>{
  const topics={revenue_model:["Our software helps customers avoid lost revenue.","Our sales team serves four revenue-generating areas."],
    recognition:["The company generates revenue from the sale of subscriptions to its software."]};
  const data={filings:[{form:"10-K",accession_number:"a"}],narratives:{"10-K":{accession:"a",topics}}};
  const result=businessProfile(data,"en");
  assert.equal(result.profile.revenue_model.length,1);
  assert.match(result.profile.revenue_model[0].detail,/sale of subscriptions/);
  assert.equal(result.cards[1].items.length,0);
});
