import {strategyGuide,styleLesson} from "./strategy-guide.ts";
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
  if(typeof raw!=="string"||raw.length<20||raw.length>2000||/[<>$%{}\d]|https?:|www\./i.test(raw))return;
  if(lang==="zh"?!/\p{Script=Han}/u.test(raw)||/(?:[a-z]{2,} +){5}/i.test(raw):/\p{Script=Han}/u.test(raw))return;
  return raw.trim();
}
export function relativeSignal(value:number,mid:number|null,peer:number|undefined,higher:boolean){
  const reference=mid!=null&&mid>0?mid:peer;
  if(!Number.isFinite(value)||(!higher&&value<=0)||!reference||!Number.isFinite(reference)||reference<=0)return;
  return higher?value>=reference:value<=reference;
}

// The thinking behind the two strategies that differ most, for the written commentary.
export function contrast(facts:NonNullable<ReturnType<typeof screenFacts>>,lang:string){
  const col=lang==="zh"?1:0;
  const ranked=facts.map(({style,checks},i)=>({style,id:strategies[i][4][0] as string,n:checks.filter(([,s])=>s!=="missing").length,
    passed:checks.filter(([,s])=>s==="pass").length})).filter(r=>r.n).sort((a,b)=>b.passed/b.n-a.passed/a.n||b.n-a.n);
  return [...new Set([ranked[0],ranked.at(-1)!])].map(({style,id})=>({style,idea:strategyGuide[id].idea[col],mistake:strategyGuide[id].trap[col]}));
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


// The cross-strategy reading: which style fits, why the styles disagree, what that
// teaches and what to check. Built from pass and fail results only.
export function assess(code:string,lang:string){
  const facts=screenFacts(code,lang);
  if(!facts)return;
  const cn=lang==="zh",t=(en:string,zh:string)=>cn?zh:en;
  const pick=(pair:readonly [string,string])=>pair[cn?1:0];
  const and=(items:string[])=>items.join(t(", ","、"));
  const rows=facts.map(({style,checks},i)=>({style,id:strategies[i][4][0] as string,checks,
    missed:checks.filter(([,s])=>s==="fail").map(([name])=>name),
    passed:checks.filter(([,s])=>s==="pass").length,n:checks.filter(([,s])=>s!=="missing").length})).filter(r=>r.n);
  const ranked=[...rows].sort((a,b)=>b.passed/b.n-a.passed/a.n||b.n-a.n);
  const best=ranked[0],worst=ranked.at(-1)!;
  const fits=rows.filter(r=>r.n===3&&r.passed===3);
  const gap=best.passed/best.n-worst.passed/worst.n;
  const g=strategyGuide[best.id],w=strategyGuide[worst.id];
  const conclusion=gap<.01?(best.passed===best.n?t("Every strategy with data approves. The case does not depend on one way of looking.","有数据的策略都认可它，这个判断不依赖某一种看法。"):
      best.passed?t("No strategy clearly stands out. The company is average from most angles.","没有哪种策略特别合适，从多数角度看都算中规中矩。"):
      t("No strategy approves. There is no style under which the current case is strong.","没有一种策略认可它，目前找不到站得住的买入理由。")):
    fits.length?t("It fits "+and(fits.map(r=>r.style))+" best and "+worst.style+" least.","它最符合"+and(fits.map(r=>r.style))+"，最不符合"+worst.style+"。"):
      t("No strategy is fully satisfied. "+best.style+" comes closest and "+worst.style+" is furthest away.","没有策略完全满足。最接近的是"+best.style+"，差得最远的是"+worst.style+"。");
  const points:{label:string;claim:string;why?:string;data?:string}[]=[];
  if(gap>=.01){
    points.push({label:t("Why do they disagree?","策略之间为什么看法不同"),
      claim:t("They ask different questions, so both can be right.","它们问的问题不一样，所以两边可以同时成立。"),
      why:t(best.style+" leans in favour because "+pick(g.likes)+". "+worst.style+" objects because "+pick(w.doubts)+".",
        best.style+"更认可它，因为"+pick(g.likes)+"。"+worst.style+"不认可，因为"+pick(w.doubts)+"。")});
    const lesson=pick(styleLesson(best.id,worst.id)),cut=lesson.search(cn?/。/:/\.\s/)+1;
    points.push({label:t("What does this teach?","对投资的启示"),claim:lesson.slice(0,cut).trim(),why:lesson.slice(cut).trim()});
  }
  const suited=fits.length?fits:best.passed?[best]:[];
  const alike=suited.some(r=>r.style===worst.style);
  if(suited.length)points.push({label:t("Who might it suit?","适合什么样的投资者"),
    claim:t("It is a better match for "+pick(strategyGuide[suited[0].id].suits)+".","更适合"+pick(strategyGuide[suited[0].id].suits)+"。"),
    why:gap>=.01&&!alike?t("It is a weaker match for "+pick(w.suits)+". Decide first which kind of return you want, then judge the company by that strategy.",
      "对"+pick(w.suits)+"来说就不太合适。先想清楚自己要哪种回报，再用对应的策略去判断，不要看到哪项达标就用哪项当理由。"):undefined});
  const target=worst.missed.length?worst:undefined;
  points.push({label:t("What to check next","下一步查什么"),
    claim:target?t("Start with the weakest link: "+and(target.missed)+".","先查最弱的一环："+and(target.missed)+"。"):t("Check whether these results can last.","确认这些好结果能不能持续。"),
    why:pick(strategyGuide[(target??best).id][target?"fix":"trap"]),
    data:rows.map(r=>r.style+" "+r.passed+"/"+r.n).join(" · ")});
  return {conclusion,points};
}
