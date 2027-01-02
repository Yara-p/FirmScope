// The caller can request at most three dated closes. The data origin,
// period and instrument type are fixed here, never supplied by the client.
export const historyRoute=/^\/v2\/history\/([A-Z][A-Z0-9]{0,6}(?:-[AB])?)\/(\d{4}-\d\d-\d\d(?:,\d{4}-\d\d-\d\d){0,2})$/;
const day=86400000;
export function selectCloses(chart,symbol,ends){
  if(chart?.meta?.symbol!==symbol || chart.meta.currency!=="USD" || chart.meta.dataGranularity!=="1d")return [];
  const times=chart.timestamp, prices=chart.indicators?.quote?.[0]?.close;
  if(!Array.isArray(times)||!Array.isArray(prices)||times.length!==prices.length)return [];
  const rows=[];
  for(const end of ends){
    const until=Date.parse(end);
    let found;
    for(let i=times.length-1;i>=0;i--){
      const ms=times[i]*1000;
      if(!Number.isFinite(ms)||ms>=until+day||ms<until-6*day)continue;
      const stamp=new Date(ms).toISOString().slice(0,10);
      if(found && found.stamp>=stamp)continue;
      if(new Date(ms).getUTCDay()%6===0)continue;
      const close=prices[i];
      if(Number.isFinite(close)&&close>0)found={end,stamp,price:Number(close.toFixed(6))};
    }
    if(found)rows.push(found);
  }
  return rows;
}

// Stock Analysis US equities use ISO session dates. c is Close, a includes
// dividends. Never accept adjusted prices, synthetic bars or a foreign listing.
export function dailyChart(json,symbol){
  if(json?.status!==200||!Array.isArray(json.data)||json.symbol&&json.symbol!==symbol||json.currency&&json.currency!=="USD")return;
  const bars=json.data.filter(b=>/^\d{4}-\d\d-\d\d$/.test(b?.t)&&Number.isFinite(Date.parse(b.t))&&
    new Date(b.t).toISOString().slice(0,10)===b.t&&(!b.symbol||b.symbol===symbol)&&
    Number.isFinite(b.c)&&b.c>0&&b.v>0&&!b.is_gap&&b.l<=b.c&&b.h>=b.c);
  return {meta:{symbol,currency:"USD",dataGranularity:"1d"},timestamp:bars.map(b=>Date.parse(b.t)/1000),
    indicators:{quote:[{close:bars.map(b=>b.c)}]}};
}

export async function historicalCloses(match){
  const [,symbol,dates]=match;
  const ends=dates.split(",");
  const now=Date.now();
  if(!ends.every(d=>Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10)===d &&
    Date.parse(d)+day<=now && now-Date.parse(d)<5*366*day))return;
  // Workers support manual/follow redirects. Never follow an upstream redirect.
  // Select the last regular trade, not the dividend-adjusted series.
  const byEnd=new Map(),issues=[];
  const controller=AbortSignal.timeout(12500);
  for(const provider of ["Yahoo Finance","Stock Analysis"]){
    try{
      const yahoo=provider==="Yahoo Finance";
      const url=yahoo?"https://query1.finance.yahoo.com/v8/finance/chart/"+symbol+"?range=5y&interval=1d&events=splits"
        :"https://api.stockanalysis.com/api/symbol/s/"+symbol+"/history?range=5Y";
      const response=await fetch(url,{
        redirect:"manual",signal:yahoo?AbortSignal.timeout(4800):controller,headers:{Accept:"application/json"}
      });
      if(!response.ok){issues.push("http-"+response.status);continue;}
      const json=await response.json();
      const chart=yahoo?json.chart?.result?.[0]:dailyChart(json,symbol);
      if(!chart)issues.push("empty");
      for(const row of selectCloses(chart,symbol,ends)){
        if(!byEnd.has(row.end)||byEnd.get(row.end).stamp<row.stamp)byEnd.set(row.end,{...row,provider});
      }
      if(ends.every(end=>byEnd.has(end)))break;
    }catch(e){issues.push(e.name==="SyntaxError"?"format":e.name==="TimeoutError"?"timeout":"network");}
  }
  const rows=ends.flatMap(end=>byEnd.get(end)??[]);
  if(!rows.length)return {symbol,rows,issues};
  return {symbol,rows};
}
