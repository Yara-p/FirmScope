import {test} from "node:test";
import assert from "node:assert/strict";
import {financialNotes} from "../../deploy/worker/financial-notes.mjs";
import {detailsFrom} from "../../deploy/worker/details.mjs";
import {enrichRows} from "../src/pages-evidence.ts";
import {supplementReport} from "../src/pages-financial-notes.ts";
import {lessons,reasons} from "../src/strategy-playbook.ts";
import {strategies} from "../src/pages-screen.ts";

const period="2025-12-31",prior="2024-12-31";
const doc={period,reportedForm:"10-K",accession_number:"K"};
const fixture=`<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
  <xbrli:context id="year"><xbrli:identifier>123</xbrli:identifier><xbrli:instant>${period}</xbrli:instant></xbrli:context>
  <xbrli:context id="part"><xbrli:identifier>123</xbrli:identifier><xbrli:segment/><xbrli:instant>${period}</xbrli:instant></xbrli:context>`;
const fact=(tag,value,context="year",unit="usd")=>`<ix:nonFraction name="us-gaap:${tag}" contextRef="${context}" unitRef="${unit}" scale="6">${value}</ix:nonFraction>`;
const table=(label,heading="In millions")=>`<table><tr>${heading} 2025 2024</tr><tr>Net income 8 6</tr>
<tr>${label} $ 11 9</tr><tr>Adjusted EBITDA 14 13</tr></table>`;
const read=html=>financialNotes(fixture+html,"0000000123",doc,[prior,period]).years;

test("Long-form reconciliations keep adjusted and ordinary EBITDA separate",()=>{
  const n=read(table("Earnings Before Interest, Taxes, Depreciation, and Amortization (EBITDA)"));
  assert.equal(n[period].ebitda,11e6);
  assert.equal(n[prior].adjusted,13e6);
  assert.equal(read(table("Adjusted earnings"))[period].ebitda,undefined);
  assert.deepEqual(read(table("EBITDA","Three months in millions")),{});
  assert.deepEqual(read(table("EBITDA","in EUR millions")),{});
  assert.equal(read(table("EBITDA")+table("EBITDA").replace("11 9","12 9"))[period].ebitda,undefined);
});

test("Consolidated current debt already includes maturities, and restricted cash is excluded",()=>{
  const n=read(fact("DebtCurrent",12)+fact("LongTermDebtCurrent",5)+fact("ShortTermBorrowings",7)+
    fact("LongTermDebtNoncurrent",50)+fact("DebtCurrent",900,"part")+fact("DebtCurrent",800,"year","eur")+
    fact("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",8)+fact("RestrictedCashAndCashEquivalents",3));
  assert.equal(n[period].debt,62e6);
  assert.equal(n[period].cash,5e6);
  assert.equal(read(fact("LinesOfCreditCurrent",20))[period].debt,20e6);
  assert.equal(read(fact("DebtLongtermAndShorttermCombinedAmount",45)+fact("DebtCurrent",6))[period].debt,45e6);
  assert.equal(read("<table><tr>in thousands 2025 2024</tr><tr>Long-term debt 50 70</tr><tr>Total debt 65 78</tr></table>")[period].debt,65000);
});

test("Matching annual updates recompute ratios and YoY without mutating the snapshot or TTM",()=>{
  const cell=(value,fy=2025)=>({fiscal_year:fy,period_end:fy===2025?period:prior,value,yoy:{}});
  const rows=Object.entries({revenue:90,total_debt:50,net_debt:null,cash_and_short_term_investments:null,ebitda:null,operating_income:12}).map(([metric_id,v])=>({metric_id,cells:[cell(v,2024),cell(v)]}));
  const base={filings:[{form:"10-K",accession_number:"K"}],financials:{rows,years:[2024,2025]},
    cards:[{metric_id:"debt_to_ebitda",unit:"x",yoy:{},current:cell(null),trend:[cell(null,2024),cell(null)],ttm:cell(8)}]};
  const notes={accession:"K",period,years:{[period]:{debt:60,reportedDebt:60,cash:10,ebitda:20,adjusted:40},[prior]:{da:13}}};
  const report=supplementReport(base,notes);
  assert.equal(report.cards[0].current.value,3);
  assert.equal(report.cards[0].yoy.value,1);
  assert.equal(report.cards[0].ttm.value,8);
  assert.equal(report.financials.rows[2].cells[1].value,50);
  assert.equal(base.cards[0].current.value,null);
  const loss=supplementReport(report,{...notes,years:{[period]:{ebitda:-1}}});
  assert.equal(loss.cards[0].current.value,null);
  assert.equal(loss.cards[0].yoy.value,null);
  assert.equal(supplementReport(base,{...notes,accession:"old"}),base);
  assert.equal(supplementReport(base,{...notes,period:prior}),base);
});

test("An expansion requires a cited supporting detail, with or without numbers",()=>{
  const rows=[{id:1,topic:"products",text:"公司销售工业设备。"}];
  const evidence=[{form:"10-K",topic:"products",line:"We sell equipment to workshops."},
    {form:"10-K",topic:"products",line:"Our precision cutting machines can process steel plates."}];
  const answer=detail=>detailsFrom({item_0:{id:2,quote:"Our precision cutting machines can process",detail}},rows,evidence,"zh");
  const extra="精密切割机可用于加工钢板。";
  assert.equal(enrichRows(rows,answer(extra),evidence,"zh")[0].extraId,2);
  assert.deepEqual(answer("精密切割机可用于加工12种钢板。"),[]);
  assert.deepEqual(answer(rows[0].text),[]);
});

test("All six strategies explain each default, fit, worked stress case and filing checks in both languages",()=>{
  for(const [,,,,ids] of strategies){
    const {fit,example,review}=lessons[ids[0]];
    for(const pair of [fit,example,review,...ids.map(id=>reasons[id])]){
      assert.match(pair[1],/\p{Script=Han}/u);
      assert.doesNotMatch(pair[0],/\p{Script=Han}/u);
      assert.ok(pair[0].length>35);
    }
    assert.ok(example.every(s=>/\d/.test(s)));
  }
});
