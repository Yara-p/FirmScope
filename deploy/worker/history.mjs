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

export async function historicalCloses(match){
  const [,symbol,dates]=match;
  const ends=dates.split(",");
  const now=Date.now();
  if(!ends.every(d=>Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10)===d &&
    Date.parse(d)+day<=now && now-Date.parse(d)<5*366*day))return;
  const response=await fetch("https://query1.finance.yahoo.com/v8/finance/chart/"+symbol+"?range=5y&interval=1d&events=splits",{
    redirect:"error",signal:AbortSignal.timeout(12000),headers:{Accept:"application/json"}
  });
  if(!response.ok)throw Error("Price history unavailable");
  const chart=(await response.json()).chart?.result?.[0];
  const rows=selectCloses(chart,symbol,ends);
  if(!rows.length)throw Error("No matching closes");
  return {symbol,rows};
}
