import test from "node:test";
import assert from "node:assert/strict";
import api from "../../deploy/worker/index.mjs";
import {fiscalPeriods} from "../../deploy/worker/filings.mjs";
import {dailyChart,historicalCloses,selectCloses} from "../../deploy/worker/history.mjs";

const chart={
  meta:{symbol:"MSFT",currency:"USD",dataGranularity:"1d"},
  timestamp:["2024-06-28","2025-06-30","2026-06-30"].map(day=>Date.parse(day)/1000),
  indicators:{quote:[{close:[446.95,497.41,373.02]}]}
};
const ends=["2024-06-30","2025-06-30","2026-06-30"];

test("Year-end prices use the last trading day on or before each actual fiscal end",()=>{
  const result=selectCloses(chart,"MSFT",ends);
  assert.equal(result.length,3);
  assert.deepEqual(result[0],{end:ends[0],stamp:"2024-06-28",price:446.95});
  assert.equal(result[2].price,373.02);
  assert.deepEqual(selectCloses(chart,"AAPL",ends),[]);
  assert.deepEqual(selectCloses(chart,"MSFT",["2025-06-29","2024-07-05"]),[]);
  assert.deepEqual(selectCloses({...chart,meta:{...chart.meta,currency:"CAD"}},"MSFT",ends),[]);
  assert.deepEqual(selectCloses({...chart,indicators:{quote:[{close:[NaN,null,-1]}]}},"MSFT",ends),[]);
});

test("History route only permits fixed symbol and fiscal date paths",async t=>{
  let calls=0;
  t.mock.method(globalThis,"fetch",async url=>{
    calls++;
    assert.match(url,/^https:\/\/query1\.finance\.yahoo\.com\/v8\/finance\/chart\/MSFT\?/);
    return Response.json({chart:{result:[chart]}});
  });
  const get=path=>api.fetch(new Request("https://example.com/v2/history/"+path,{
    headers:{Origin:"https://yara-p.github.io","CF-Connecting-IP":"192.0.2.1"}
  }),{REQUESTS:{limit:async()=>({success:true})}});
  const res=await get("MSFT/"+ends.join(","));
  assert.equal((await res.json()).rows.length,3);
  for(const path of ["MSFT/2024-06-30?source=other","url/2024-06-30","MSFT/2024-02-31","MSFT/2024-06-30,"+ends.join(",")])
    assert.ok((await get(path)).status>=400);
  assert.equal(calls,1);
});

const bars=chart.timestamp.map((t,i)=>({t:new Date(t*1000).toISOString().slice(0,10),
  c:chart.indicators.quote[0].close[i],a:300,v:100,h:510,l:360}));

test("Provider throttling falls back to daily close without dividend adjustment",async t=>{
  const calls=[];
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    calls.push(new URL(url).hostname);
    assert.equal(options.redirect,"manual");
    return calls.length===1?new Response(null,{status:429}):Response.json({status:200,data:bars});
  });
  const result=await historicalCloses([null,"MSFT",ends.join(",")]);
  assert.deepEqual(calls,["query1.finance.yahoo.com","api.stockanalysis.com"]);
  assert.deepEqual(result.rows.map(r=>r.price),[446.95,497.41,373.02]);
  assert.ok(result.rows.every(r=>r.provider==="Stock Analysis"));
});

test("A secondary source can fill gaps while keeping verified primary closes",async t=>{
  const partial={...chart,indicators:{quote:[{close:[null,497.41,null]}]}};
  t.mock.method(globalThis,"fetch",async url=>url.includes("yahoo")?
    Response.json({chart:{result:[partial]}}):Response.json({status:200,data:[bars[0],bars[2]]}));
  const result=await historicalCloses([null,"MSFT",ends.join(",")]);
  assert.deepEqual(result.rows.map(r=>r.provider),["Stock Analysis","Yahoo Finance","Stock Analysis"]);
});

test("Reject stale, mismatched, synthetic, zero-volume and impossible secondary bars",()=>{
  const read=(data,options={})=>selectCloses(dailyChart({status:200,data,...options},"MSFT"),"MSFT",ends);
  assert.deepEqual(read(bars,{currency:"CAD"}),[]);
  assert.deepEqual(read(bars,{symbol:"GOLF"}),[]);
  for(const bad of [{v:0},{t:"2024-06-13"},{c:800},{t:"2024-06-31"},{is_gap:true},{symbol:"GOLF"}])
    assert.deepEqual(read([{...bars[0],...bad}]),[]);
});

test("Unindexed issuers use unique SEC annual periods, excluding quarters and future dates",()=>{
  const year=new Date().getUTCFullYear()-1;
  const dates=[year,year,year-1,year-2,year-3,year,year+2].map(y=>y+"-09-28");
  const result=fiscalPeriods({form:["40-F","40-F","20-F","10-K","10-K","10-Q","20-F"],
    filingDate:dates.map(d=>d.slice(0,4)+"-11-01"),reportDate:dates});
  assert.deepEqual(result,[dates[3],dates[2],dates[0]]);
});
