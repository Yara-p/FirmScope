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
