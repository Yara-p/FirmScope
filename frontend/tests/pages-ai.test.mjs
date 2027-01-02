import { reviewInput, translationBatches, validateReview, validateTranslations } from "../src/pages-review.ts";
import { known } from "../src/pages-translations.ts";
import { restoreAmounts, translationPrompt } from "../../deploy/worker/generation.mjs";
import msft from "../../backend/tests/fixtures/msft_companyfacts_subset.json" with {type:"json"};

import { test } from "node:test";
import assert from "node:assert/strict";
import { parse } from "../../deploy/worker/generation.mjs";
import api, { ProfileCache } from "../../deploy/worker/index.mjs";
import { selectEvidence, fingerprint } from "../src/pages-evidence.ts";
import { businessProfile } from "../src/pages-business.ts";
import { gzipSync } from "node:zlib";

const doc=(form,accession_number)=>({form,accession_number,filing_date:"2026-08-05"});
const report={
  filings:[doc("10-K","annual"),doc("10-Q","quarter"),doc("8-K","other")],
  narratives:{
    "10-K":{accession:"annual",topics:{intro:["We produce steel fasteners."],customers:["We supply industrial factories."],risks:["Input costs may rise."]},groups:[{name:"reported",rows:[]}]},
    "10-Q":{accession:"quarter",topics:{sales:["Sales rose 12%."]}},
    "8-K":{accession:"other",topics:{products:["Do not include this."]}}
  }
};
const evidence=selectEvidence(report);
const hash=await fingerprint(evidence);
const origin="https://yara-p.github.io";
const url="https://example.com/v1/0000000001/en/"+hash;
const request=(path=url,source=origin)=>new Request(path,{headers:{Origin:source,"CF-Connecting-IP":"192.0.2.1"}});
const rows=[{id:1,topic:"intro",text:"The company makes fasteners."},{id:2,topic:"customers",text:"Factories buy its products."}];
const ok={limit:async()=>({success:true})};

test("AI only sees matching SEC reports and refreshes with revised evidence",async()=>{
  assert.equal(evidence.length,4);
  const updated=structuredClone(report);
  updated.filings.unshift(doc("10-Q","new"));
  assert.equal(selectEvidence(updated).length,3);
  assert.notEqual(await fingerprint(selectEvidence(updated)),hash);
  updated.narratives["10-Q"].accession="new";
  assert.notEqual(await fingerprint(selectEvidence(updated)),hash);
});

test("validate model output against evidence IDs, language and numbers",()=>{
  const bad=[{id:7,text:"Missing source"},{text:"Growth of 2%",id:4},{text:"https://example.com"},{text:"中文摘要"},{topic:"private"}];
  const cited=rows.map(r=>({...r,quote:evidence[r.id-1].line}));
  const output=JSON.stringify({rows:[...cited,...bad.map(x=>({...cited[0],topic:"products",...x,quote:x.id===7?"no such quote here":cited[0].quote}))]});
  assert.deepEqual(parse({choices:[{message:{content:output}}]},evidence,"en"),rows);
  assert.deepEqual(parse({response:{rows:[{...cited[0],id:2,text:rows[0].text+" [12]"}]}},evidence,"en"),[rows[0]]);
  assert.deepEqual(parse({response:output},evidence,"zh").map(r=>r.text),["中文摘要"]);
  assert.deepEqual(parse({response:{rows:cited}},evidence,"en"),rows);
});

test("the original profile and profit breakdown survive partial AI coverage",()=>{
  const before=businessProfile(report,"en");
  const after=businessProfile(report,"en",{evidence,rows});
  assert.deepEqual(before.groups,after.groups);
  assert.deepEqual(before.fields,[]);
  assert.equal(after.fields.length,1);
  assert.equal(after.fields[0][1][0].detail,"We supply industrial factories.");
  assert.ok(after.intro.detail.endsWith(evidence[0].line));
  assert.ok(!after.intro.text.includes("AI ·"));
});

test("no prompt proxy or unrestricted URLs, and throttle excess requests",async()=>{
  for(const req of [request(url,"https://elsewhere.test"),request(url+"?q=prompt"),request(url.replace("/en/","/other/")),new Request(url,{method:"POST"})])
    assert.equal((await api.fetch(req,{})).status,403);
  assert.equal((await api.fetch(request(),{REQUESTS:{limit:async()=>({success:false})}})).status,429);
});

test("concurrent visitors share generation, stale sources are rejected and quota errors leave cached results usable",async t=>{
  let calls=0,downloads=0;
  t.mock.method(globalThis,"fetch",async path=>{
    assert.equal(path,origin+"/FirmScope/reports/0000000001.bin");
    downloads++;
    return new Response(gzipSync(JSON.stringify(report)));
  });
  const store=new Map();
  const object=new ProfileCache({storage:{get:k=>store.get(k),put:(k,v)=>store.set(k,v),delete:k=>store.delete(k)}},{
    GENERATIONS:ok,AI:{run:async(_,input)=>{
      calls++;
      assert.ok(!input.messages[1].content.includes("Do not include"));
      if(calls>1)throw Error("quota");
      return {response:{rows:rows.map(r=>({...r,quote:evidence[r.id-1].line}))}};
    }}
  });
  const env={REQUESTS:ok,PROFILES:{idFromName:id=>id,get:()=>object}};
  const lookup=(path)=>api.fetch(request(path),env);
  const both=await Promise.all([lookup(),lookup()]);
  for(const r of both)assert.deepEqual((await r.json()).rows,rows);
  assert.equal((await lookup()).status,200);
  assert.equal(calls,1);
  assert.equal(downloads,1);
  assert.equal((await lookup(url.replace(hash,"a".repeat(64)))).status,409);
  assert.equal(calls,1);
  const zh=url.replace("/en/","/zh/");
  assert.equal((await lookup(zh)).status,503);
  assert.equal((await lookup(zh)).status,429);
  assert.equal((await lookup()).status,200);
  assert.equal(calls,2);
});

test("A single model response supplies both summaries, even without profile excerpts",async()=>{
  const net=msft.facts["us-gaap"].NetIncomeLoss.units.USD.filter(f=>f.form==="10-K" && f.fp==="FY").at(-1);
  const data={filings:[],cards:[],latest_fiscal_year:net.fy,red_flags:[],
    financials:{rows:[{metric_id:"net_income",cells:[{fiscal_year:net.fy,value:net.val}]}]}};
  const digest=await fingerprint(reviewInput(data,[]));
  const path="https://example.com/v2/0000789019/zh/"+digest+"/review";
  const review={financial:"本财年公司实现了正的净利润。",overall:"从盈利表现来看，需要进一步核实现金流。"};
  let calls=0;
  const storage=new Map();
  const obj=new ProfileCache({storage},{GENERATIONS:ok,AI:{run:async(_,input)=>{
    calls++;
    assert.match(input.messages[0].content,/Simplified Chinese/);
    assert.match(input.messages[1].content,/net_income/);
    return {response:review};
  }}});
  obj.loadReport=async()=>data;
  storage.put=storage.set;
  for(const res of await Promise.all([obj.fetch(request(path)),obj.fetch(request(path))]))
    assert.deepEqual((await res.json()).review,review);
  assert.equal((await obj.fetch(request(path))).status,200);
  assert.equal(calls,1);
  assert.equal((await obj.fetch(request(path.replace(digest,hash)))).status,409);
  assert.equal(validateReview(review,"en"),undefined);
  assert.equal(validateReview({...review,overall:"增长了 15%。"},"zh"),undefined);
  assert.equal(validateReview({financial:review.financial},"zh"),undefined);
});

test("Translated evidence covers expanded AI details and risks without leaking the English source",()=>{
  const text="公司生产钢制紧固件。";
  const translated={...known,[evidence[0].line]:text,"Input costs may rise.":"投入成本可能上升。"};
  const profile=businessProfile(report,"zh",{evidence,rows:[{...rows[0],text},{topic:"risks",id:3,text:"投入成本上升"}]},translated);
  assert.equal(profile.intro.text,text);
  assert.ok(profile.intro.detail.endsWith(text));
  assert.equal(profile.riskTitles.get(evidence[2].line),"投入成本上升");
  assert.doesNotMatch(JSON.stringify([profile.intro.text,profile.intro.detail]),/We produce|Sales rose|AI ·/);
  const changed=structuredClone(report);
  changed.filings[0].accession_number="replacement";
  // No translations for unused raw sentences or superseded filings.
  assert.deepEqual(translationBatches(changed,known).flat(),[]);
  assert.ok(!businessProfile(report,"en",{evidence,rows}).intro.text.includes("AI ·"));
});

test("Translate new risk headings by exact source and reject unsupported figures",async()=>{
  const line="Input costs may rise.";
  const data={filings:[],detail:{risks:[line]}};
  const lines=translationBatches(data,known)[0];
  const path="https://example.com/v2/0000789019/zh/"+await fingerprint(lines)+"/lines-0";
  const storage=new Map();
  storage.put=storage.set;
  const rows=[{id:1,text:"投入成本可能上升。"}];
  const obj=new ProfileCache({storage},{GENERATIONS:ok,AI:{run:async()=>({response:{rows}})}});
  obj.loadReport=async()=>data;
  const result=await (await obj.fetch(request(path))).json();
  assert.equal(validateTranslations(result.rows,lines)[line],rows[0].text);
  assert.equal(Object.keys(validateTranslations([{id:1,text:"上涨 12%。"},{id:1,text:line}],lines)).length,0);
  assert.equal((await api.fetch(request(path.replace("/zh/","/en/")),{})).status,403);
});

test("Currency amounts stay bound to the source and gross profit is not a rate",()=>{
  const lines=["Gross margin increased $8.9 billion or 17%."];
  assert.match(translationPrompt(lines).messages[1].content,/\[USD0\]/);
  const rows=restoreAmounts([{id:1,text:"毛利率增加 [USD0]，增幅为 17%。"}],lines);
  assert.equal(validateTranslations(rows,lines)[lines[0]],"毛利润增加 8.9 十亿美元，增幅为 17%。");
  assert.deepEqual(restoreAmounts([{id:1,text:"毛利润增加 8.9 亿美元，增幅为 17%。"}],lines),[]);
});

test("Structured profile rejects internal promotion as services and keeps risks attached to their own IDs",()=>{
  const sales="We sell directly to consumers through our online shop.";
  const marketing="We provide product education to retail partners.";
  const risk="The loss of a single supplier could interrupt production.";
  const evidence=[sales,marketing,risk].map((line,i)=>({form:"10-K",topic:i===2?"risks":"products",line}));
  const result=parse({response:{
    services:[{id:2,quote:marketing,text:"Education subscriptions."}],
    channels:[{id:1,quote:sales,text:"Direct online sales."}],
    risks:{risk_3:"Supplier concentration",risk_1:"Misclassified channel",risk_4:"Missing source"}
  }},evidence,"en");
  assert.deepEqual(result,[{id:1,topic:"channels",text:"Direct online sales."},{id:3,topic:"risks",text:"Supplier concentration"}]);
});

test("Management discussion must belong to the current annual report",()=>{
  const data=structuredClone(report);
  data.narratives["10-K"].context={business:["The flagship brand makes industrial valves."],discussion:["Cash fell due to working capital needs."]};
  Object.assign(data,{cards:[],latest_fiscal_year:2025,red_flags:[],financials:{rows:[{metric_id:"revenue",cells:[{fiscal_year:2025,value:100}]}]}});
  assert.equal(reviewInput(data,selectEvidence(data)).discussion.length,1);
  assert.ok(selectEvidence(data).some(e=>e.line.includes("valves")));
  data.filings[0].accession_number="new";
  assert.deepEqual(reviewInput(data,selectEvidence(data)).discussion,[]);
  assert.equal(selectEvidence(data).some(e=>e.line.includes("valves")),false);
});

test("A conflicting quote must not attach acquisition plans to an e-commerce bullet",()=>{
  const evidence=[
    "We offer products direct to consumers via our eCommerce websites.",
    "We also evaluate acquisition opportunities to grow the business.",
    "We also introduce new product innovations each year."
  ].map(line=>({form:"10-K",topic:"products",line}));
  const row={id:1,topic:"channels",text:"通过电商网站直接向消费者销售部分产品。"};
  const run=(id,quote)=>parse({response:{rows:[{...row,id,quote}]}},evidence,"zh");
  assert.deepEqual(run(1,evidence[1].line),[row]);
  assert.deepEqual(run(2,evidence[1].line),[]);
  assert.deepEqual(run(2,evidence[2].line),[]);
  assert.deepEqual(run(1,"Unrelated sentence without verified source."),[]);
});
