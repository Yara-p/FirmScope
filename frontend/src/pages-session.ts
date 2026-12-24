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

export type LastPrice={price:string;stamp:string;provider:"Stocklake"|"Market History"};

function previousSession(day:string) {
  let d=Date.parse(day);
  do{d-=86400000;}while(!tradingDay(new Date(d).toISOString().slice(0,10)));
  return new Date(d).toISOString().slice(0,10);
}

export function lastSession(now:number) {
  const {day,minute}=local(now);
  return tradingDay(day)&&minute>=close(day)?day:previousSession(day);
}

export function recent(day:string,now=Date.now()){
  const end=lastSession(now);
  return day===end || day===previousSession(end);
}

function matches(input:unknown,symbol:string){
  return typeof input==="string" && input.toUpperCase().replaceAll("-",".")===symbol;
}

// Never read a streaming trade, extended session, adjustment or gap-filled bar.
export function dailyClose(data:Record<string,unknown>,symbol:string,provider:LastPrice["provider"],now=Date.now()){
  const market=provider==="Market History";
  if(!market && !matches(data.symbol,symbol))return;
  if(data.currency && data.currency!=="USD")return;
  const rows=market?data.bars:data.history;
  if(!Array.isArray(rows))return;
  const end=lastSession(now),floor=previousSession(end);
  let found:LastPrice|undefined;
  for(const row of rows){
    if(!row || (market && (!matches(row.symbol,symbol)||row.is_gap!==false)))continue;
    const stamp=market?row.timestamp?.slice?.(0,10):row.date;
    const price=row.close;
    if(typeof stamp!=="string" || (stamp!==floor && stamp!==end) || typeof price!=="number" ||
       !Number.isFinite(price)||price<=0 || (found && found.stamp>=stamp))continue;
    found={provider,price:String(price),stamp};
  }
  return found;
}
