// All rates are decimals, cash values and share counts use matching scales.
export function median(values: (number | null)[]) {
  const xs = values.filter((v): v is number => v != null && Number.isFinite(v)).sort((a,b) => a-b);
  return xs.length ? (xs[Math.floor((xs.length-1)/2)] + xs[Math.floor(xs.length/2)]) / 2 : null;
}

export type Inputs = {sales:number; growth:number; margin:number; rate:number; terminal:number; debt:number; shares:number};
export function dcf(inputs: Inputs) {
  const {sales,growth,margin,rate,terminal,debt,shares} = inputs;
  if (!Object.values(inputs).every(Number.isFinite) || sales<=0 || shares<=0 || growth<=-1 ||
      rate<=0 || terminal<=-1 || terminal>=rate || margin<=0) return null;
  let revenue = sales, pv = 0;
  const years = Array.from({length:10}, (_, i) => {
    const year = i+1;
    const g = growth + Math.max(0,year-5)/5 * (terminal-growth);
    revenue *= 1+g;
    const cash = revenue*margin;
    const discounted = cash / (1+rate)**year;
    pv += discounted;
    return {year, g, revenue, cash, discounted};
  });
  const residual = years[9].cash*(1+terminal)/(rate-terminal)/(1+rate)**10;
  const enterprise = pv+residual;
  const equity = enterprise-debt;
  const value = equity/shares;
  return Number.isFinite(value) && Number.isFinite(enterprise)
    ? {value, years, pv, residual, enterprise, equity} : null;
}

function solve(fn:(x:number)=>number, target:number, lo:number, hi:number) {
  const a = fn(lo), b = fn(hi);
  if (!Number.isFinite(target) || !(target>=Math.min(a,b) && target<=Math.max(a,b))) return null;
  for(let i=0;i<80;i++) {
    const mid = (lo+hi)/2;
    if ((fn(mid)<target) === (a<b)) lo=mid;
    else hi=mid;
  }
  return (lo+hi)/2;
}
export function impliedGrowth(inputs:Inputs, price:number) {
  return price>0 && dcf(inputs) ? solve(g=>dcf({...inputs,growth:g})?.value ?? NaN, price,-.9,2) : null;
}

// Fixed coupon, bullet redemption at 100. Settlement on a coupon date.
export function bond(coupon:number, years:number, freq:number, yieldRate:number) {
  const periods = years*freq;
  if (![1,2,4].includes(freq) || !Number.isInteger(periods) || periods<1 || years>100 ||
      !Number.isFinite(coupon) || coupon<0 || !Number.isFinite(yieldRate) || yieldRate<=-freq) return null;
  const factor = 1+yieldRate/freq;
  let price = 0, weighted = 0, convexity = 0;
  for(let i=1;i<=periods;i++) {
    const pv = (100*coupon/freq+(i===periods ? 100 : 0))/factor**i;
    price += pv;
    weighted += pv*i/freq;
    convexity += pv*i*(i+1)/(freq*factor)**2;
  }
  if (!(price>0) || !Number.isFinite(price+weighted+convexity)) return null;
  return {price, duration:weighted/price/factor, convexity:convexity/price};
}
export function ytm(coupon:number, years:number, freq:number, price:number) {
  return price>0 ? solve(y=>bond(coupon,years,freq,y)?.price ?? NaN,price,-.5,1.5) : null;
}

// Deterministic independent triangular draws. The bounded ranges keep terminal growth below WACC.
export function simulate(model:Inputs, widths:number[], n=10000) {
  const base=dcf(model);
  if (!base || widths.length!==4 || widths.some(v=>v<0 || !Number.isFinite(v)) || n<1 || n>10000) return null;
  const [g,m,r,t]=widths;
  const low={...model,growth:model.growth-g,margin:model.margin-m,rate:model.rate-r,terminal:model.terminal-t};
  const high={...model,growth:model.growth+g,margin:model.margin+m,rate:model.rate+r,terminal:model.terminal+t};
  if(!dcf(low) || !dcf(high) || high.terminal>=low.rate) return null;
  let seed=74621;
  function draw(x:number,w:number) {
    seed=(Math.imul(1664525,seed)+1013904223)>>>0;
    const u=seed/4294967296;
    return x+w*(u<.5?Math.sqrt(2*u)-1:1-Math.sqrt(2-2*u));
  }
  const values:number[]=[];
  for(let i=0;i<n;i++){
    const run=dcf({...model,growth:draw(model.growth,g),margin:draw(model.margin,m),
      rate:draw(model.rate,r),terminal:draw(model.terminal,t)});
    if(!run)return null;
    values.push(run.value);
  }
  values.sort((a,b)=>a-b);
  const first=values[0],span=values[n-1]-first;
  const counts=new Array<number>(40).fill(0);
  if(!Number.isFinite(span)||!span)return null;
  const edges=Array.from({length:41},(_,i)=>first+span*(i/40));
  for(const v of values)counts[Math.min(39,Math.floor((v-first)/span*40))]++;
  const q=(x:number)=>values[Math.round((n-1)*x)];
  const labels={growth:"growth",margin:"fcf_margin",rate:"wacc",terminal:"terminal_growth"} as const;
  const rows=(Object.keys(labels) as (keyof typeof labels)[]).map(k=>{
    const a=dcf({...model,[k]:low[k]})!.value,b=dcf({...model,[k]:high[k]})!.value;
    return {param:labels[k],low_input:low[k],high_input:high[k],value_at_low:a,value_at_high:b,spread:Math.abs(a-b),note:null};
  }).sort((a,b)=>b.spread-a.spread);
  const assumptions=[{...low,rate:high.rate},model,{...high,rate:low.rate}];
  const cases=assumptions.map(inputs=>({inputs,result:dcf(inputs)!}));
  if(cases.some(c=>!c.result))return null;
  return {values,rows,cases,dist:{unavailable_reason:null,n,n_valid:n,histogram:{edges,counts},p10:q(.1),p50:q(.5),p90:q(.9)},
    bear:cases[0].result.value,base:base.value,bull:cases[2].result.value};
}

// Same price bands as backend/app/analysis/valuation_page.py::_price_signal.
export function priceBands(dist:{p10:number;p50:number;p90:number},price:number,roundToCents=false){
  const {p10,p50,p90}=dist;
  if(![p10,p50,p90].every(Number.isFinite)||p50<=0||p10>p50||p90<p50)return null;
  const buy=roundToCents?Math.floor(p50*80+1e-9)/100:p50*0.8;
  const sell=roundToCents?Math.ceil(p90*100-1e-9)/100:p90;
  const zone=Number.isFinite(price)&&price>0?(price<=buy?0:price>=sell?2:1):null;
  return {buy,sell,zone};
}

// Roll enterprise value forward one year, excluding year one's distributed
// cash flow. Net debt and diluted shares are held constant.
export function projectedShareValue(model:Inputs,result:NonNullable<ReturnType<typeof dcf>>){
  const ev=result.enterprise*(1+model.rate)-result.years[0].cash;
  const value=(ev-model.debt)/model.shares;
  return Number.isFinite(value)&&value>0?value:null;
}
