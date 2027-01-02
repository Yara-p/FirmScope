import {detailPrompt,detailsFrom} from "../../deploy/worker/details.mjs";
import {test} from "node:test";
import assert from "node:assert/strict";
import {annualReading} from "../src/pages-annual-reading.ts";
import {investorVoice,riskBatches,validateRiskNotes} from "../src/pages-insights.ts";
import {reviewInput,validateReview} from "../src/pages-review.ts";
import {riskSections,researchPassages} from "../../deploy/worker/reading.mjs";
import {reviewContent,reviewPrompt} from "../../deploy/worker/generation.mjs";

const heading="A loss of key manufacturing facilities could disrupt distribution.";
const body="Assembly depends on two facilities outside the main sales region. A prolonged outage would require moving work to alternative plants.";
const sample={filings:[{form:"10-K",accession_number:"A"},{form:"10-Q",accession_number:"Q"}],narratives:{
  "10-K":{accession:"A",topics:{risks:[heading]},riskDetails:{[heading]:[body]},context:{research:{drivers:["Annual driver"],economics:["Sales are seasonal."],strategy:["Build a plant."]}}},
  "10-Q":{accession:"Q",context:{research:{drivers:["Interim driver"]}}}
}};
test("Risk extraction skips the summary list and stops before the next disclosure",()=>{
  const {details}=riskSections(["Item 1A. Risk Factors","•"+heading,"•Other risks","§"+heading,body,
    "§Currency changes could impair results.","Revenue from overseas customers is exposed to changes in currency rates."],[heading]);
  assert.equal(details[heading].join(" "),body);
  assert.equal(riskSections(["§"+heading,"§Unrelated heading",body],[heading]).details[heading],undefined);
});
test("Risk evidence can be recovered when the heading is a sentence within a paragraph",()=>{
  assert.ok(riskSections([body+" "+heading],[heading]).details[heading].length);
});
test("Only the matching disclosure supports each risk analysis",()=>{
  const batch=riskBatches(sample)[0];
  const risk={title:"生产基地集中",core:"两座工厂一旦停产，交货就会中断。",exposure:"生产环节依靠主要销售地区以外的两座工厂。",impact:"若停工持续，转移生产可能拉长交货周期。",monitor:"观察存货周转放慢时运输费用是否同步上涨。"};
  const valid=r=>validateRiskNotes({risk_0:r},batch,"zh")[heading];
  assert.deepEqual(valid(risk),risk);
  assert.equal(valid({...risk,impact:"运输成本将上升 46%。"}),undefined);
  assert.equal(valid({...risk,impact:risk.exposure}),undefined);
  assert.equal(valid({...risk,monitor:"We expect an improvement."}),undefined);
  assert.deepEqual(riskBatches({...sample,filings:[]}),[]);
});
test("House style removes first-person openings while preserving customer and supplier types",()=>{
  assert.equal(investorVoice("公司通过经销渠道向保险公司销售软件。我们提供支持。"),"通过经销渠道向保险公司销售软件。提供支持。");
  assert.equal(investorVoice("We supply our dealers.","ABC"),"ABC supplies ABC’s dealers.");
  assert.doesNotMatch(investorVoice("Our customers rely on our products. We serve retailers."),/\b(we|our)\b/i);
});
test("Management drivers, strategy and interim facts stay distinct, with no stale annual supplement",()=>{
  const data={...sample,latest_fiscal_year:2025,cards:[],red_flags:[],financials:{rows:[{metric_id:"revenue",cells:[{fiscal_year:2025,value:100}]}]}};
  const dataIn=reviewInput(data,[]);
  assert.deepEqual(dataIn.initiatives,["Build a plant."]);
  const packed=JSON.parse(reviewPrompt(dataIn,"zh").messages[1].content);
  assert.deepEqual(packed.annualDrivers,["Annual driver"]);
  assert.deepEqual(packed.interimOnly,["Interim driver"]);
  assert.equal(reviewInput({...data,annualChanged:true},[]).annualDrivers,undefined);
  assert.equal(reviewInput({...data,filings:sample.filings.slice(0,1)},[]).interim,undefined);
  const facts=researchPassages(["Net sales increased in the region primarily due to higher volume and pricing.","We intend to expand production by building another assembly facility."],[],false);
  assert.equal(facts.drivers.length,1);
  assert.equal(facts.strategy.length,1);
});
test("Only complete validated review fields survive interrupted model output",()=>{
  const result=reviewContent({response:'{"overall":"Higher costs offset volume growth.","financial":"Operating cash covered spending.","profit":"Sales rose 300%.","cash":"bad'});
  assert.equal(validateReview(result,"en").overall,"Higher costs offset volume growth.");
  assert.equal(validateReview(result,"en").profit,undefined);
  assert.equal(result.cash,undefined);
});
test("Statement conclusions state a direction in words and keep the figures apart",()=>{
  const entries={gross_profit:[77,80],operating_income:[40,39],revenue:[100,110],net_income:[30,28],operating_cash_flow:[40,35],capex:[10,8],free_cash_flow:[30,27],dividends_paid:[4,10],share_repurchases:[20,23]};
  const build=over=>({latest_fiscal_year:2025,red_flags:[],financials:{rows:Object.entries({...entries,...over}).map(([metric_id,values])=>({metric_id,cells:values.map((value,i)=>({fiscal_year:2024+i,value}))}))}});
  const out=annualReading(build(),false);
  assert.match(out.profit.claim,/赚得却更少/);
  assert.match(out.cash.claim,/收回来的现金比去年少/);
  assert.match(out.balance.claim,/发给股东的钱超过/);
  assert.match(out.quality.claim,/利润仍有现金支撑，但/);
  for(const en of [true,false])for(const {claim} of Object.values(annualReading(build(),en)))assert.doesNotMatch(claim,/\d/);
  assert.match(annualReading(build({net_debt:[5,-3]}),false).balance.claim,/现金比借款还多/);
  assert.match(annualReading(build({operating_income:[-5,-9]}),true).profit.claim,/loss widened/);
  assert.match(annualReading(build({capex:[10,20],operating_cash_flow:[40,41],free_cash_flow:[30,21]}),false).cash.claim,/投资加大/);
  const empty=annualReading({latest_fiscal_year:2025,red_flags:[],financials:{rows:[]}},true);
  assert.ok(Object.values(empty).every(r=>r.claim===""&&r.data===""));
});

test("Channel and execution details prefer evidence beyond the summary and reject unrelated dependencies",()=>{
  const evidence=[
    "Retailers distribute our products in Europe.",
    "We provide product education and in-shop merchandising to dealers.",
    "We intend to expand the product range.",
    "We plan to demonstrate new products at dealer events.",
    "We depend on retailers and distributors for product support.",
    "An interruption in the cloud network could stop shipments."
  ].map(line=>({line,form:"10-K",topic:"products"}));
  const rows=[{id:1,topic:"channels",text:"Products reach dealers."},{id:3,topic:"growth_focus",text:"Broaden the range."},{id:5,topic:"key_dependencies",text:"Retailers support sales."}];
  const prompt=detailPrompt(rows,evidence,"en");
  const {questions}=JSON.parse(prompt.messages[1].content);
  assert.ok(questions[0].preferredIds.includes(2));
  assert.ok(questions[1].preferredIds.includes(4));
  assert.deepEqual(detailsFrom({item_2:{id:6,quote:"An interruption in the cloud network",detail:"Network failure can delay shipping."}},rows,evidence,"en"),[]);
});
