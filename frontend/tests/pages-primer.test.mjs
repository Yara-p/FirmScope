import {test} from "node:test";
import assert from "node:assert/strict";
import {primerInput,validatePrimer} from "../src/pages-primer.ts";
import {industryClaims,industryInput,industryStats,validateIndustry} from "../src/pages-industry.ts";
import {businessProfile} from "../src/pages-business.ts";

const passages=[["Products","The Acme line covers pumps and valves for water utilities."],["Products","Service contracts last 5 years and are billed monthly."],
  ["Customers","We sell to 240 municipal utilities and to builders."],["Competition","We compete with Borealis on reliability and delivery time."]];
const doc={accession:"K",topics:{},context:{primer:passages}};
const data={filings:[{form:"10-K",accession_number:"K",filing_date:"2026-02-01",document:"https://www.sec.gov/a.htm"}],narratives:{"10-K":doc}};

test("The business outline needs the current filing and enough readable paragraphs",()=>{
  assert.equal(primerInput(data,"business").passages.length,4);
  assert.equal(primerInput({...data,narratives:{"10-K":{...doc,accession:"old"}}},"business"),undefined);
  assert.equal(primerInput({...data,narratives:{"10-K":{...doc,context:{primer:passages.slice(0,2)}}}},"business"),undefined);
});
test("Outline items keep only names and figures printed in the filing, with the paragraph cited",()=>{
  const input=primerInput(data,"business");
  const out=validatePrimer({summary:"为供水企业提供设备和长期维护。",products:[
    {title:"Acme 泵和阀门",detail:"这些产品主要供城市供水系统使用。另外还销售 Zenith 压缩机。",ids:[1]},
    {title:"维护合同",detail:"维护合同期为 5 年，按月向客户收费。服务过 999 家客户。",ids:[2]},
    {title:"没有出处的产品",detail:"这一条没有引用任何段落，不能显示。",ids:[88]}
  ],customers:[{title:"市政供水企业",detail:"客户包括 240 家市政供水企业和建筑商。",ids:[1]}]},input,"zh");
  assert.deepEqual(out.products.map(p=>p.title),["Acme 泵和阀门","维护合同"]);
  assert.doesNotMatch(out.products[0].detail,/Zenith/);
  assert.doesNotMatch(out.products[1].detail,/999/);
  assert.ok(out.customers[0].ids.includes(3));
  const brief=businessProfile(data,"zh",undefined,{},false,out);
  const products=brief.fields.find(([name])=>name==="产品与服务")[1];
  assert.equal(products.length,2);
  assert.match(products[0].url,/^https:\/\/www\.sec\.gov\/a\.htm#:~:text=The%20Acme/);
});
const values=(sales,growth,margin)=>[sales,growth,margin];
const directory={peerKeys:["revenue","revenue_yoy","operating_margin"],entries:[["AAA","","1"],["BBB","","2"],["CCC","","3"]],profiles:{
  1:{sic:"10",values:values(50,.2,.3)},2:{sic:"10",values:values(900,.1,.2)},3:{sic:"10",values:values(40,.05,.1)},4:{sic:"10",values:values(30,-.1,.05)},
  5:{sic:"10",values:values(20,.04,null)},6:{sic:"10",values:values(10,.03,.12)},7:{sic:"99",values:values(9999,1,1)}}};
test("Industry figures use the same code, skip missing values and exclude the company from medians",()=>{
  const s=industryStats(directory,"1",p=>p.sic==="10");
  assert.equal(s.size,5);
  assert.equal(s.growing+"/"+s.growthCount,"4/5");
  assert.equal(s.metrics.operating_margin.count,4);
  assert.equal(s.metrics.revenue_yoy.mid,.04);
  assert.equal(s.topNames[0],"BBB");
  const claims=industryClaims(s,true,"AAA");
  assert.match(claims.growth,/growing/);
  assert.match(claims.competition,/few large companies/);
  assert.match(claims.position,/ahead/);
  for(const claim of Object.values(claims))assert.doesNotMatch(claim,/\d/);
});
test("Loss-making small peers do not hide the leaders' profit, and net cash is not a debt weakness",()=>{
  const row=(...v)=>({sic:"10",values:v});
  const s=industryStats({peerKeys:["revenue","revenue_yoy","operating_margin","net_debt_to_ebitda"],entries:[],profiles:{1:row(50,.2,.3,-.4),2:row(900,.1,.4,-.9),3:row(5,.1,-.3,-.6),4:row(4,.1,-.5,-.8)}},"1",()=>true);
  assert.ok(s.pooled>.38&&s.metrics.operating_margin.mid<0);
  const claims=industryClaims(s,true,"AAA");
  assert.match(claims.barriers,/scale itself/);
  assert.doesNotMatch(claims.position,/debt/);
});
test("Industry prose must cite a source, stay free of figures and match the filing and code",()=>{
  assert.equal(industryInput(data,undefined),undefined);
  assert.deepEqual(industryInput(data,"100"),{task:"industry",accession:"K",sic:"0100"});
  const point={claim:"需求来自老旧管网的更换。",why:"城市管网到了更换年龄，订单不太受经济周期影响。",refs:[0]};
  const raw={overall:"行业稳定，但增长取决于市政预算。",points:{growth:point,dependence:{...point,claim:"高度依赖政府拨款和预算安排。"},competition:{...point,refs:[9]},barriers:{...point,why:"毛利率达到 40% 以上，新公司难进入。"}}};
  const view=validateIndustry(raw,"zh",[{label:"AAA 10-K",url:"https://www.sec.gov/a"}]);
  assert.deepEqual(Object.keys(view.points),["growth","dependence"]);
  assert.equal(validateIndustry({...raw,points:{growth:point}},"zh",view.sources),undefined);
});
