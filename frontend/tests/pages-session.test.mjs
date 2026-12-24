import {test} from "node:test";
import assert from "node:assert/strict";
import {recentQuote} from "../src/pages-session.ts";

const quote=(stamp,now,price=100)=>recentQuote({t:Date.parse(stamp)/1000,c:price},Date.parse(now));
test("reject stale, future and invalid prices without falling back to quarterly fund data",()=>{
  const now="2026-12-23T18:30Z";
  for(const time of ["2026-09-30T20:00Z","2026-12-22T21:00Z","2026-12-23T17:59Z","2026-12-23T21:00Z"])
    assert.equal(quote(time,now),undefined);
  for(const c of [NaN,Infinity,"100",0,-1])assert.equal(quote(now,now,c),undefined);
  assert.equal(quote("2026-12-23T18:15Z",now).stamp,"2026-12-23 13:15 ET");
});
test("use the most recent session across holidays and refuse a midday print after close",()=>{
  const end="2026-12-23T21:00Z";
  assert.equal(quote("2026-12-23T19:30Z",end),undefined);
  assert.equal(quote(end,"2026-12-24T13:10Z").price,"100");
  assert.equal(quote("2026-12-24T18:00Z","2026-12-27T17:00Z").price,"100");
  assert.equal(quote(end,"2026-12-27T17:00Z"),undefined);
  assert.equal(quote("2026-12-24T18:00Z","2026-12-28T14:31Z"),undefined);
  assert.equal(quote("2026-07-02T20:00Z","2026-07-06T13:29Z").stamp,"2026-07-02 16:00 ET");
});
