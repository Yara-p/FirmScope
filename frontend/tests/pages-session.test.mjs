import {test} from "node:test";
import assert from "node:assert/strict";
import {recentQuote,stocklakeQuote,sessionLabel,refreshAfter} from "../src/pages-session.ts";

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


const now=Date.parse("2026-12-24T01:10Z");
const observed={symbol:"MSFT",price:123.45,currency:"USD",asset_type:"EQUITY",price_as_of:"2026-12-24T00:58:18.206000+00:00"};
test("guest quotes use the actual observation time in New York, including after hours",()=>{
  const result=stocklakeQuote(observed,"MSFT",now);
  assert.equal(result.price,"123.45");
  assert.equal(result.stamp,"2026-12-23 19:58 ET");
  assert.equal(sessionLabel(result,now),"after");
  const close=stocklakeQuote({...observed,price_as_of:"2026-12-23"},"MSFT",now);
  assert.equal(sessionLabel(close,now),"close");
  assert.equal(close.stamp,"2026-12-23");
  assert.equal(sessionLabel(close,Date.parse("2026-12-24T16:00Z")),"previous");
  assert.equal(refreshAfter(now),900000);
});
test("reject wrong issuers, asset classes and unreliable dates",()=>{
  for (const change of [{symbol:"TSLA"},{price:null},{currency:"EUR"},{asset_type:"INDEX"},{price:0},
    {price_as_of:null,updated_at:observed.price_as_of},{price_as_of:"2026-12-24T17:00:00Z"},
    {price_as_of:"2026-09-30"},{price_as_of:"2026-12-23T14:22:10"}]){
    assert.equal(stocklakeQuote({...observed,...change},"MSFT",now),undefined);
  }
  assert(stocklakeQuote({...observed,symbol:"BRK-B"},"BRK.B",now));
  assert.equal(stocklakeQuote({...observed,symbol:"BRK-A"},"BRK.B",now),undefined);
});
