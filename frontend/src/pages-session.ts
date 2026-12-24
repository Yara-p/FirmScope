// New York exchange holidays and early closes. https://www.nyse.com/markets/hours-calendars
const holidays=new Set([
  "2026-01-01","2026-01-19","2026-02-16","2026-04-03","2026-05-25","2026-06-19","2026-07-03","2026-09-07","2026-11-26","2026-12-25",
  "2027-01-01","2027-01-18","2027-02-15","2027-03-26","2027-05-31","2027-06-18","2027-07-05","2027-09-06","2027-11-25","2027-12-24",
  "2028-01-17","2028-02-21","2028-04-14","2028-05-29","2028-06-19","2028-07-04","2028-09-04","2028-11-23","2028-12-25",
]);
const shortDays=new Set(["2026-11-27","2026-12-24","2027-11-26","2028-07-03","2028-11-24"]);
const eastern=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
function local(ms:number) {
  const p=Object.fromEntries(eastern.formatToParts(ms).map(x=>[x.type,x.value]));
  return {day:p.year+"-"+p.month+"-"+p.day,minute:+p.hour*60+(+p.minute),time:p.hour+":"+p.minute};
}
const tradingDay=(day:string)=>![0,6].includes(new Date(day).getUTCDay())&&!holidays.has(day);
const close=(day:string)=>shortDays.has(day)?780:960;

// Reject an earlier session, a stale intraday trade or an unverified closing price.
export function recentQuote(data:{c?:number;t?:number},now=Date.now()){
  if(typeof data.c!=="number" || !Number.isFinite(data.c) || data.c<=0 ||
     typeof data.t!=="number" || !Number.isInteger(data.t)) return;
  const timestamp=data.t*1000;
  if(timestamp>now+60000 || now-timestamp>5*86400000) return;
  const current=local(now), trade=local(timestamp);
  let session=current.day;
  if(current.minute<570) session=new Date(Date.parse(session)-86400000).toISOString().slice(0,10);
  while(!tradingDay(session))session=new Date(Date.parse(session)-86400000).toISOString().slice(0,10);
  if(trade.day!==session || trade.minute<570) return;
  if(current.day===session && current.minute<close(session)){
    if(now-timestamp>20*60000) return;
  }else if(trade.minute<close(session)-5)return;
  return {price:String(data.c),stamp:trade.day+" "+trade.time+" ET",timestamp};
}

export type LastPrice={
  price:string; stamp:string; timestamp:number; provider:"Stocklake"|"Finnhub"; dateOnly:boolean;
};

function previousSession(day:string) {
  let d=Date.parse(day);
  do{d-=86400000;}while(!tradingDay(new Date(d).toISOString().slice(0,10)));
  return new Date(d).toISOString().slice(0,10);
}

export function lastSession(now:number) {
  const {day,minute}=local(now);
  return tradingDay(day)&&minute>=570?day:previousSession(day);
}

// A provider update time can be newer than the price itself. Only price_as_of
// dates the observation. A date without a time denotes a regular session close.
export function stocklakeQuote(row:Record<string,unknown>,symbol:string,now=Date.now()):LastPrice|undefined{
  const price=row.price, asOf=row.price_as_of;
  if(typeof row.symbol!=="string" || row.symbol.toUpperCase().replaceAll("-",".")!==symbol ||
     row.currency!=="USD" || (row.asset_type && row.asset_type!=="EQUITY" && row.asset_type!=="ETF") ||
     typeof price!=="number" || !Number.isFinite(price) || price<=0 || typeof asOf!=="string") return;
  const dateOnly=/^\d{4}-\d{2}-\d{2}$/.test(asOf);
  if(!dateOnly&&!/^\d{4}-\d{2}-\d{2}T.*(Z|[+-]\d\d:\d\d)$/.test(asOf))return;
  const timestamp=Date.parse(asOf);
  if(!Number.isFinite(timestamp) || timestamp>now+60_000)return;
  const trade=local(timestamp),current=local(now);
  const day=dateOnly?asOf:trade.day;
  if(!tradingDay(day) || day<previousSession(lastSession(now)) || day>current.day)return;
  if(dateOnly && current.day===day && current.minute<close(day))return;
  return {price:String(price),stamp:dateOnly?day:day+" "+trade.time+" ET",timestamp,dateOnly,provider:"Stocklake"};
}

export function sessionLabel(q:LastPrice,now=Date.now()){
  const day=q.stamp.slice(0,10),trade=local(q.timestamp);
  if(day<lastSession(now))return "previous";
  if(q.dateOnly)return "close";
  if(trade.minute<570)return "pre";
  if(trade.minute>close(day))return "after";
  if(trade.minute===close(day))return "close";
  return "last";
}

export function refreshAfter(now:number){
  const {day,minute}=local(now);
  // Preserve the daily guest allowance outside the trading and extended sessions.
  return tradingDay(day)&&minute>=240&&minute<1220?15*60_000:6*60*60_000;
}
