import {test} from "node:test";
import assert from "node:assert/strict";
import {dailyClose,lastSession} from "../src/pages-session.ts";

test("regular close, daylight saving, half days, weekends and holidays",()=>{
  for(const [time,day] of [
    ["2026-12-23T20:59Z","2026-12-22"],["2026-12-23T21:00Z","2026-12-23"],
    ["2026-12-24T17:59Z","2026-12-23"],["2026-12-24T18:00Z","2026-12-24"],
    ["2026-12-28T15:00Z","2026-12-24"],["2026-07-06T19:59Z","2026-07-02"],
    ["2026-07-06T20:00Z","2026-07-06"]])assert.equal(lastSession(Date.parse(time)),day);
});
test("only completed sessions, even when the feed includes newer trades",()=>{
  const now=Date.parse("2026-12-23T18:00Z");
  const history=[{date:"2026-12-23",close:111},{date:"2026-12-22",close:100},{date:"2026-12-21",close:95}];
  const data={symbol:"MSFT",price:999,history};
  assert.equal(dailyClose(data,"MSFT","Stocklake",now).price,"100");
  assert.equal(dailyClose(data,"MSFT","Stocklake",now+4*3600000).price,"111");
  assert.equal(dailyClose(data,"OTHER","Stocklake",now),undefined);
  assert.equal(dailyClose({...data,history:[]},"MSFT","Stocklake",now),undefined);
});
test("reject wrong symbols, synthetic bars, stale dates and invalid prices",()=>{
  const now=Date.parse("2026-12-23T22:00Z");
  const bar={symbol:"MSFT",timestamp:"2026-12-23T05:00:00Z",close:100,is_gap:false};
  const read=(edit)=>dailyClose({bars:[{...bar,...edit}]},"MSFT","Market History",now);
  assert.equal(read({}).stamp,"2026-12-23");
  for(const edit of [{symbol:"AAPL"},{is_gap:true},{timestamp:"2026-12-21"},{timestamp:"2026-12-24"},
    ...[NaN,Infinity,"100",0,-1].map(close=>({close}))])assert.equal(read(edit),undefined);
});
