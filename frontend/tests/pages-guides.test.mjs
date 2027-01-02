import test from "node:test";
import assert from "node:assert/strict";
import {guide,reading} from "../src/metric-guide.ts";
import {example} from "../src/metric-examples.ts";
import {practice} from "../src/metric-practice.ts";
import {strategyGuide} from "../src/strategy-guide.ts";
import {strategies,ids} from "../src/pages-screen.ts";

test("Every indicator provides a bilingual calculation, interpretation and worked example",()=>{
  for(const [key,row] of Object.entries(guide)){
    assert.equal(row.length,4,key);
    assert.ok(row.every(Boolean),key);
    for(const en of [true,false]){
      assert.ok(reading(key,en),key);
      assert.match(example(key,en),/\d/,key);
      assert.equal(/\p{Script=Han}/u.test(example(key,en)),!en,key);
    }
  }
});

test("The six investment styles explain interactions and divergences for every screening metric",()=>{
  for(const strategy of strategies){
    const details=strategyGuide[strategy[4][0]];
    assert.equal(details.length,4);
    assert.ok(details.every(line=>line.length>35));
  }
  for(const id of [...ids,"ps","pb","ev_ebit","ebit_ev","ev_sales","earnings_yield"]){
    assert.ok(practice(id,true)?.length>40,id);
    assert.ok(practice(id,false)?.length>20,id);
  }
});
