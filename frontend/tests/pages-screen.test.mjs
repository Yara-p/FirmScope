import test from "node:test";
import assert from "node:assert/strict";
import {relativeSignal,ids,screen,screenFacts,screenText} from "../src/pages-screen.ts";
import {guide} from "../src/metric-guide.ts";
import {translationBatches,validateTranslations} from "../src/pages-review.ts";
import {businessProfile} from "../src/pages-business.ts";
import {ProfileCache} from "../../deploy/worker/index.mjs";
import {fingerprint} from "../src/pages-evidence.ts";

test("Multiples favor low values, yields favor high values and unknowns stay unrated",()=>{
  assert.equal(relativeSignal(5,10,1,false),true);
  assert.equal(relativeSignal(12,10,15,false),false);
  assert.equal(relativeSignal(.03,.04,undefined,true),false);
  assert.equal(relativeSignal(.05,.04,undefined,true),true);
  assert.equal(relativeSignal(12,null,15,false),true);
  assert.equal(relativeSignal(-1,10,15,false),undefined);
  assert.equal(relativeSignal(NaN,10,15,true),undefined);
  assert.equal(relativeSignal(12,null,undefined,true),undefined);
});
test("All six screens have distinct indicators and bilingual guides",()=>{
  assert.equal(new Set(ids).size,18);
  for(const key of ids)assert.ok(guide[key]?.length===4 && guide[key].every(Boolean),key);
  assert.equal(screen(1,1,true),"p");
  assert.equal(screen(2,1,false),"f");
  assert.equal(screen(NaN,1,false),"x");
  assert.equal(screenFacts("x".repeat(18)),undefined);
  assert.equal(screenFacts("f".repeat(16)+"<>"),undefined);
  assert.equal(screenText("An unsupported price of $100 is forecast.","en"),undefined);
});
test("Strategy analysis uses localized tests, updates when results change and rejects mismatched requests",async()=>{
  const storage=new Map(),calls=[];
  storage.put=storage.set;
  const cache=new ProfileCache({storage},{GENERATIONS:{limit:async()=>({success:true})},
    AI:{run:async(_,opts)=>{calls.push(JSON.parse(opts.messages[1].content));return {analysis:"防御型指标与成长指标存在分歧，仍需关注利润和现金流的变化。"}}}});
  const code="ffxppppfxpfxpfxpfx";
  const hash=await fingerprint(screenFacts(code,"zh"));
  const query=c=>cache.fetch(new Request("https://example.org/v2/0001672013/zh/"+hash+"/screen-"+c));
  assert.equal((await query(code)).status,200);
  assert.equal((await query(code)).status,200);
  assert.equal((await query("p".repeat(18))).status,409);
  assert.equal(calls.length,1);
  assert.deepEqual(calls[0].strategies.map(r=>r.style),["质量投资","价值投资"]);
  assert.deepEqual(calls[0].results,["质量投资中达标的指标为投入资本回报率、营业利润率、经营现金流 / 净利润","价值投资中未达标的指标为市盈率、市现率（自由现金流）"]);
});
test("Expanded risks require the same filing and translated dates retain amounts",()=>{
  const heading="One disruption at a manufacturing or distribution center could adversely affect our ability to serve customers.";
  const detail="As of December 31, 2025, we had $950.3 million of indebtedness.";
  const doc={accession:"a",topics:{products:[heading]},riskDetails:{[heading]:[detail]}};
  const data={filings:[{form:"10-K",accession_number:"a"}],narratives:{"10-K":doc}};
  assert.deepEqual(businessProfile(data,"en").fields,[]);
  assert.deepEqual(businessProfile(data,"en").riskDetails[heading],[detail]);
  assert.ok(translationBatches(data,{}).flat().includes(detail));
  const text="截至2025年12月31日，我们的债务为950.3百万美元。";
  assert.equal(validateTranslations([{id:1,text}],[detail])[detail],text);
  assert.equal(validateTranslations([{id:1,text:text.replace("950","960")}],[detail])[detail],undefined);
  doc.accession="old";
  assert.equal(translationBatches(data,{}).length,0);
});
