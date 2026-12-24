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

test("Desktop profiles have the same expandable rows in all languages",()=>{
  for(const ticker of ["AAPL","MSFT","NVDA","CHTR","AMZN","TSLA","GOOGL","GOOG","META"]){
    const profiles=["en","zh","mix"].map(lang=>businessProfile(ticker,lang));
    for(const group of ["customers","channels","moat","growth_focus","key_dependencies","revenue_model"]){
      const [en,zh,mix]=profiles.map(p=>p[group]);
      assert.ok(en.length>0);
      assert.equal(en.length,zh.length);
      assert.deepEqual(zh,mix);
      for(const [i,row] of en.entries()){
        assert.ok(row.detail);
        assert.doesNotMatch(row.text+row.detail,/\p{Script=Han}/u);
        assert.match(zh[i].detail,/\p{Script=Han}/u);
      }
    }
  }
  assert.equal(businessProfile("MSFT","en").revenue_model.length,4);
  assert.equal(businessProfile("MSFT","en").products.length,6);
  assert.equal(businessProfile("OTHER","zh"),undefined);
});
