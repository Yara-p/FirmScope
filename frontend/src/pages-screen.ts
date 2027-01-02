// All numerical screening stays in the browser. The model receives only
// the names of the tests and their three possible outcomes.
export const strategies=[
  ["Value","价值投资","Look for inexpensive earnings and cash flow. A low multiple can also reflect deteriorating profits.","关注盈利和现金流对应的买入成本。低倍数也可能反映盈利将下滑。",["pe","pfcf","ev_ebitda"]],
  ["Quality","质量投资","Check whether capital earns a strong return and profits convert to cash. Compare margins within the same industry.","结合资本回报、利润空间和现金兑现程度判断盈利质量。利润率宜与同行比较。",["roic","operating_margin","ocf_to_net_income"]],
  ["Growth at a reasonable price","合理价格成长（GARP）","Compare price with historical earnings and sales growth. Check whether the growth can persist before extrapolating.","结合营收与每股收益增速判断估值能否得到成长支撑。历史增速未必能延续。",["peg","eps_cagr_3y","revenue_cagr_3y"]],
  ["Dividend income","股息投资","Check the cash yield and whether profits and cash can sustain distributions. A falling share price can inflate yield.","同时看股息率、分红对利润的占用和现金覆盖。股价下跌也会推高股息率。",["dividend_yield","payout_ratio","dividend_cover"]],
  ["Free cash flow","自由现金流投资","Look for cash left after investment relative to sales, market value and debt. Check for deferred spending.","关注再投资后留下的现金相对于营收、市值和债务的规模。留意资本开支是否暂时推迟。",["fcf_yield","fcf_margin","fcf_to_debt"]],
  ["Defensive balance sheet","防御型投资","Stress-test debt, interest coverage and short-term liquidity together. Financial firms require different tests.","从杠杆、利息保障和短期流动性评估抗压能力。金融机构需另用行业标准。",["debt_to_ebitda","interest_coverage","current_ratio"]]
] as const;
export const tests:Record<string,[string,string,number,"%"|"×",boolean]>={
  pe:["P/E","市盈率",20,"×",false],pfcf:["P/FCF","市现率（自由现金流）",20,"×",false],ev_ebitda:["EV/EBITDA","企业价值 / EBITDA",12,"×",false],
  roic:["ROIC","投入资本回报率",10,"%",true],operating_margin:["Operating margin","营业利润率",15,"%",true],ocf_to_net_income:["OCF / Net income","经营现金流 / 净利润",1,"×",true],
  peg:["Trailing PEG","历史市盈增长比",1.5,"×",false],eps_cagr_3y:["EPS 3Y CAGR","每股收益三年复合增速",10,"%",true],revenue_cagr_3y:["Revenue 3Y CAGR","营收三年复合增速",8,"%",true],
  dividend_yield:["Dividend yield","股息率",3,"%",true],payout_ratio:["Payout ratio","股利支付率",75,"%",false],dividend_cover:["FCF / Dividends","自由现金流 / 股息",1.2,"×",true],
  fcf_yield:["FCF yield","自由现金流收益率",4,"%",true],fcf_margin:["FCF margin","自由现金流率",10,"%",true],fcf_to_debt:["FCF / Total debt","自由现金流 / 总债务",20,"%",true],
  debt_to_ebitda:["Debt / EBITDA","总债务 / EBITDA",3,"×",false],interest_coverage:["Interest coverage","利息保障倍数",4,"×",true],current_ratio:["Current ratio","流动比率",1.5,"×",true]
};
export const ids=strategies.flatMap(s=>s[4]);
export function screen(value:number,limit:number,higher:boolean){
  return !Number.isFinite(value)||!Number.isFinite(limit)?"x":(higher?value>=limit:value<=limit)?"p":"f";
}
export function screenFacts(code:string,lang="en"){
  if(!/^[pfx]{18}$/.test(code)||!/[pf]/.test(code))return;
  const col=lang==="zh"?1:0;
  return strategies.map((row,i)=>({style:row[col],checks:row[4].map((key,j)=>[tests[key][col],
    ({p:"pass",f:"fail",x:"missing"} as Record<string,string>)[code[3*i+j]]])}));
}
export function screenText(raw:unknown,lang:string){
  if(typeof raw!=="string"||raw.length<20||raw.length>1200||/[<>$%{}\d]|https?:|www\./i.test(raw))return;
  if(lang==="zh"?!/\p{Script=Han}/u.test(raw)||/(?:[a-z]{2,} +){5}/i.test(raw):/\p{Script=Han}/u.test(raw))return;
  return raw.trim();
}
export function relativeSignal(value:number,mid:number|null,peer:number|undefined,higher:boolean){
  const reference=mid!=null&&mid>0?mid:peer;
  if(!Number.isFinite(value)||(!higher&&value<=0)||!reference||!Number.isFinite(reference)||reference<=0)return;
  return higher?value>=reference:value<=reference;
}

// Rank on observed checks only. Select examples before generation to keep
// the model from attributing a test to a different strategy.
export function comparison(facts:NonNullable<ReturnType<typeof screenFacts>>,lang:string){
  const assessed=facts.map(({style,checks})=>{
    const passed=checks.filter(([,s])=>s==="pass").map(([name])=>name);
    const missed=checks.filter(([,s])=>s==="fail").map(([name])=>name);
    return {style,passed,missed,n:passed.length+missed.length};
  }).filter(r=>r.n);
  const best=(field:"passed"|"missed")=>assessed.filter(r=>r[field].length)
    .sort((a,b)=>b[field].length/b.n-a[field].length/a.n || b.n-a.n)[0];
  const good=best("passed"),weak=best("missed");
  const cn=lang==="zh";
  const parts=[];
  if(good)parts.push(good.style+(cn?"中达标的指标为":" passed on ")+good.passed.join(cn?"、":", "));
  if(weak)parts.push(weak.style+(cn?"中未达标的指标为":" missed on ")+weak.missed.join(cn?"、":", "));
  if(!good||!weak)parts.push(cn?"可评估的各项结论一致。":"All available checks agree.");
  return parts;
}
