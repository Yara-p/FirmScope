// Run with Node 22.18+ using node --test frontend/tests/pages-models.test.mjs
import {test} from "node:test";
import assert from "node:assert/strict";
import {dcf,impliedGrowth,bond,ytm,median} from "../src/pages-models.ts";

const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8, a+" differs from "+b);
const inputs={sales:100,growth:.08,margin:.17,rate:.1,terminal:.025,debt:12,shares:20};
test("DCF matches Python run_dcf and reverse calculation",()=>{
  const result=dcf(inputs);
  near(result.value,15.122406828913157);
  near(result.years[4].g,.08);
  near(result.years[9].g,.025);
  near(impliedGrowth(inputs,result.value),inputs.growth);
  assert.equal(dcf({...inputs,terminal:.1}),null);
  assert.equal(dcf({...inputs,shares:0}),null);
  assert.equal(dcf({...inputs,debt:NaN}),null);
  assert.equal(impliedGrowth(inputs,1e10),null);
});
test("price and duration match Python credit model",()=>{
  const result=bond(.05,10,2,.046);
  near(result.price,103.17755320530068);
  near(result.duration,7.845942827635965);
  near(ytm(.05,10,2,result.price),.046);
  near(bond(.05,10,2,0).price,150);
  near(bond(0,5,1,.04).price,100/1.04**5);
  assert.equal(ytm(.04,5,1,-1),null);
  assert.equal(bond(.05,5.25,2,.05),null);
});
test("peer medians skip missing values and preserve zero",()=>{
  assert.equal(median([null,0,1]),.5);
  assert.equal(median([5,null,1,3]),3);
  assert.equal(median([]),null);
});
