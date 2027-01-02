import test from "node:test";
import assert from "node:assert/strict";
import {companyTab, companyTabs} from "../src/company-tabs.ts";

test("Local and public company pages share five tabs and restore retired links to the overview",()=>{
  assert.deepEqual(companyTabs.map(t=>t.id),["info","industry","valuation","chat","notes"]);
  for(const tab of companyTabs)assert.equal(companyTab(tab.id),tab);
  for(const key of [undefined,"credit","bond","bonds","unknown"])assert.equal(companyTab(key).id,"info");
});
