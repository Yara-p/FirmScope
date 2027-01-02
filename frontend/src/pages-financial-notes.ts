import type {Cell,Change} from "./lib/companyInfo";
import type {Filings,Report} from "./pages-research";

export type AnnualAmounts={ebitda?:number;adjusted?:number;da?:number;debt?:number;due?:number;long?:number;cash?:number;combined?:number;restricted?:number;noteDebt?:number;reportedDebt?:number};
export type FinancialNotes={accession:string;period:string;years:Record<string,AnnualAmounts>;comparative?:{fields?:string[];end:string;accession:string;document:string}};

function change(out:Change,value:number,prior:number|null|undefined,kind:"x"|"pp"|"pct"){
  const valid=prior!=null&&Number.isFinite(prior)&&(kind!=="pct"||prior>0);
  Object.assign(out,{kind:valid?kind:null,value:valid?(kind==="pct"?value/prior-1:value-prior):null,
    formula:valid?(kind==="pct"?"本期 / 上年 − 1":"本期 − 上年"):null,unavailable_reason:valid?null:"本期或上年缺数据"});
}

// A filing supplements the matching statement snapshot. Do not mix older
// denominators with a newly filed year or copy an FY ratio into TTM.
export function supplementReport(data:Filings,notes?:FinancialNotes):Filings{
  const base=data as Report,table=base.financials;
  if(!notes||!table||!base.cards||data.annualChanged||
    data.filings.find(f=>f.form==="10-K")?.accession_number!==notes.accession||
    !table.rows.some(r=>r.cells.at(-1)?.period_end===notes.period))return data;
  const report={...base,financials:structuredClone(table),cards:structuredClone(base.cards)};
  const rows=report.financials.rows;
  const cell=(id:string,year:number)=>rows.find(row=>row.metric_id===id)?.cells.find(c=>c.fiscal_year===year);
  const amount=(id:string,year:number)=>cell(id,year)?.value??NaN;
  const touched=new Set<number>();
  for(const year of table.years){
    const end=cell("revenue",year)?.period_end;
    if(!end)continue;
    const n=notes.years[end];
    if(!n)continue;
    const source=(field:string)=>notes.comparative?.end===end&&notes.comparative.fields?.includes(field)?notes.comparative.accession:notes.accession;
    const input=(field:string,value:number)=>({value,period_end:end,accessions:[source(field)]});
    const set=(target:Cell|undefined,v:number|undefined,inputs:Record<string,unknown>)=>{
      if(!target||target.period_end!==end||!Number.isFinite(v)||target.value===v)return;
      Object.assign(target,{value:v,unavailable_reason:null,check:null,inputs});
      touched.add(year);
    };
    const debt=cell("total_debt",year),cash=cell("cash_and_short_term_investments",year),eb=cell("ebitda",year);
    if(n.debt!=null&&n.debt>=0&&(debt?.value==null||n.reportedDebt===n.debt||n.noteDebt===n.debt||n.long!=null&&n.due!=null))
      set(debt,n.debt,n.due!=null&&n.long!=null&&n.due+n.long===n.debt?
        {current:input("due",n.due),long_term_debt_noncurrent:input("long",n.long)}:
        {total_debt:input("debt",n.debt)});
    if(cash?.value==null&&n.cash!=null&&n.cash>=0)set(cash,n.cash,{cash_and_short_term_investments:input("cash",n.cash)});
    if(n.ebitda!=null)set(eb,n.ebitda,{ebitda:input("ebitda",n.ebitda)});
    else if(eb?.value==null&&n.da!=null)set(eb,amount("operating_income",year)+n.da,{operating_income:input("operating_income",amount("operating_income",year)),depreciation_amortization:input("da",n.da)});
    if(touched.has(year)||cell("net_debt",year)?.value==null)
      set(cell("net_debt",year),amount("total_debt",year)-amount("cash_and_short_term_investments",year),
        {total_debt:input("debt",amount("total_debt",year)),cash_and_short_term_investments:input("cash",amount("cash_and_short_term_investments",year))});
    if(!touched.has(year)&&!touched.has(year-1))continue;
    const ebitda=amount("ebitda",year),total=amount("total_debt",year),net=amount("net_debt",year),interest=amount("interest_expense",year);
    const capital=(y:number)=>amount("equity",y)+amount("net_debt",y);
    const avg=(capital(year)+capital(year-1))/2;
    const tax=report.cards.find(c=>c.metric_id==="effective_tax_rate")?.trend.find(t=>t.fiscal_year===year)?.value;
    const ratios:Record<string,number>={
      debt_to_ebitda:ebitda>0?total/ebitda:NaN,net_debt_to_ebitda:ebitda>0?net/ebitda:NaN,
      ebitda_to_interest:interest>0?ebitda/interest:NaN,
      fcf_to_debt:total>0?amount("free_cash_flow",year)/total:NaN,
      roic:avg>0&&tax!=null&&tax>=0&&tax<=.5?amount("operating_income",year)*(1-tax)/avg:NaN
    };
    for(const card of report.cards){
      const v=ratios[card.metric_id];
      const invalid=card.metric_id.endsWith("debt_to_ebitda")&&ebitda<=0||card.metric_id==="fcf_to_debt"&&total<=0;
      if(!Number.isFinite(v)&&!invalid)continue;
      for(const target of [card.current,...card.trend]){
        if(target.fiscal_year!==year)continue;
        if(invalid){
          Object.assign(target,{value:null,inputs:null,check:null,unavailable_reason:card.metric_id==="fcf_to_debt"?"Debt ≤ 0":"EBITDA ≤ 0"});
          if(target===card.current)Object.assign(card.yoy,{value:null,kind:null,formula:null});
          continue;
        }
        const keys:Record<string,Record<string,number>>={
          debt_to_ebitda:{total_debt:total,ebitda},net_debt_to_ebitda:{net_debt:net,ebitda},
          ebitda_to_interest:{ebitda,interest_expense:interest},fcf_to_debt:{free_cash_flow:amount("free_cash_flow",year),total_debt:total},
          roic:{avg_invested_capital:avg,effective_tax_rate:tax??NaN,operating_income:amount("operating_income",year)}
        };
        set(target,v,keys[card.metric_id]);
      }
    }
  }
  for(const year of table.years){
    if(!touched.has(year)&&!touched.has(year-1))continue;
    for(const key of ["ebitda","total_debt","cash_and_short_term_investments","net_debt"]){
      const c=cell(key,year);
      if(c?.value!=null&&c.yoy&&cell(key,year-1))change(c.yoy,c.value,amount(key,year-1),"pct");
    }
    for(const c of report.cards){
      if(c.current.fiscal_year!==year||c.current.value==null||!["debt_to_ebitda","net_debt_to_ebitda","ebitda_to_interest","fcf_to_debt","roic"].includes(c.metric_id))continue;
      change(c.yoy,c.current.value,c.trend.find(v=>v.fiscal_year===year-1)?.value,c.unit==="x"?"x":"pp");
    }
  }
  return report;
}
