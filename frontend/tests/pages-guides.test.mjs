import test from "node:test";
import assert from "node:assert/strict";
import {guide,reading} from "../src/metric-guide.ts";
import {lesson,lessonIds} from "../src/metric-lessons.ts";
import {assess,contrast,ids,screenFacts,strategies} from "../src/pages-screen.ts";
import {strategyGuide} from "../src/strategy-guide.ts";

const han=/\p{Script=Han}/u;
test("Every indicator keeps a bilingual formula and interpretation",()=>{
  for(const [key,row] of Object.entries(guide)){
    assert.equal(row.length,4,key);
    assert.ok(row.every(Boolean),key);
    for(const en of [true,false])assert.ok(reading(key,en),key);
  }
});

test("Explanations say what it is, why it matters and how to read it, without sample arithmetic",()=>{
  for(const id of lessonIds){
    assert.ok(guide[id]||id==="effective_tax_rate",id);
    for(const en of [true,false])for(const text of Object.values(lesson(id,en))){
      assert.ok(text.length>=6,id);
      assert.equal(han.test(text),!en,id);
      assert.doesNotMatch(text,/[÷×=]|\$\d|\d+ ?元/,id);
    }
  }
  const cards="revenue_yoy gross_margin operating_margin net_margin roe roic effective_tax_rate fcf_margin ocf_to_net_income capex_to_revenue rd_to_revenue asset_turnover dso dio dpo current_ratio net_debt_to_ebitda debt_to_ebitda debt_to_assets interest_coverage diluted_shares_change sbc_to_revenue payout_ratio revenue_cagr_3y revenue_cagr_5y eps_cagr_3y".split(" ");
  const multiples=["pe","ps","pb","ev_ebitda","ev_ebit","pfcf","fcf_yield","ev_sales","ebit_ev","dividend_yield","earnings_yield"];
  for(const id of [...cards,...multiples,...ids])assert.ok(lesson(id,false),id);
});

test("Each strategy explains its idea, its three questions, its blind spot and the next step",()=>{
  for(const row of strategies){
    const entry=strategyGuide[row[4][0]];
    for(const field of ["idea","how","trap","next"]){
      assert.ok(entry[field][0].length>40&&!han.test(entry[field][0]),field);
      assert.ok(entry[field][1].length>20&&han.test(entry[field][1]),field);
    }
    for(const id of row[4])for(const field of ["asks","pass","miss"])assert.equal(entry.tests[id][field].length,2,id);
  }
});

test("The cross-strategy reading explains the disagreement and never uses a missing result",()=>{
  for(const lang of ["zh","en"]){
    const split=assess("fffppppppxxxxxxfff",lang);
    assert.equal(split.points.length,4);
    assert.ok(split.points.every(p=>p.claim&&han.test(p.claim+p.label)===(lang==="zh")));
    assert.ok(split.points.every(p=>!/undefined|NaN/.test([p.claim,p.why,p.data].join())));
    assert.match(split.conclusion,lang==="zh"?/质量投资.*最不符合/:/Quality.*least/);
    assert.doesNotMatch(split.conclusion,/Dividend|股息/);
    assert.equal(assess("p".repeat(18),lang).points.length,2);
    assert.equal(assess("f".repeat(18),lang).points.length,1);
  }
  assert.equal(assess("x".repeat(18),"en"),undefined);
  assert.deepEqual(contrast(screenFacts("fffppp"+"x".repeat(12)),"en").map(r=>r.style),["Quality","Value"]);
});
