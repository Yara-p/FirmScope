// Annual, consolidated USD amounts only. Reject conflicting repetitions and
// dimensioned facts (segments, individual notes, subsidiaries, maturities).
const attr=(s,k)=>s.match(new RegExp("\\b"+k+"\\s*=\\s*[\"']([^\"']+)[\"']","i"))?.[1];
const text=s=>s.replace(/<[^>]*>/g," ").replace(/&(?:nbsp|#160|#8203);/gi," ").replace(/\s+/g," ").trim();
function record(book,key,value){
  if(Number.isFinite(value)&&Math.abs(value)<1e16)book[key]=key in book&&book[key]!==value?NaN:value;
}
const date=/^\d{4}-\d\d-\d\d$/;
function disclosures(html,allowed){
  const years={};
  for(const [table] of html.matchAll(/<table\b[^>]*>[\s\S]*?<\/table>/gi)){
    if(!/ebitda|earnings|total debt|depreciation and amortization/i.test(table))continue;
    const rows=[...table.matchAll(/<tr\b[^>]*>[\s\S]*?<\/tr>/gi)].map(([s])=>text(s)).filter(Boolean);
    const header=rows.slice(0,4).join(" ");
    if(/three months|quarter|six months|nine months|segment (?:profit|income|ebitda)|€|£|\b(?:CAD|GBP|EUR)\b/i.test(header))continue;
    const unit=header.match(/\b(thousands|millions|billions)\b/i)?.[1]?.toLowerCase();
    if(!unit)continue;
    const factor={thousands:1e3,millions:1e6,billions:1e9}[unit];
    const labels=rows.slice(0,4).map(s=>s.match(/\b20\d{2}\b/g)??[]).find(a=>a.length>=2&&a.length<=5&&a.every((y,i)=>!i||+a[i-1]===+y+1));
    if(!labels||!allowed.has(labels[0]))continue;
    const body=rows.join(" ");
    if(/segment EBITDA|EBITDA by segment|EBITDA margin by|unconsolidated affiliate/i.test(body))continue;
    const reconciliation=/net (?:income|earnings|loss|profit)|income (?:before|from)|operating (?:income|profit)|profit before/i.test(body);
    for(const line of rows){
      const found=line.match(/^(?:(adjusted)\s+)?(EBITDA|earnings before interest,?\s+tax(?:es)?,?\s+depreciation,?\s+(?:and|&(?:amp;)?)\s+amortization(?:\s*\(EBITDA\))?|total debt|depreciation and amortization)(?:\s+\([a-z]\))?\s+(\$?\s*[-(0-9].*)$/i);
      if(!found||/[%;]/.test(line))continue;
      const key=/^total debt$/i.test(found[2])?"noteDebt":/^depreciation/i.test(found[2])?"da":found[1]?"adjusted":"ebitda";
      if(key==="noteDebt"?!/short.term debt|long.term debt|total debt to EBITDA/i.test(body):!reconciliation)continue;
      const amounts=found[3].replace(/[$,]/g,"").replace(/\(\s*([\d.]+)\s*\)/g,"-$1").trim().split(/\s+/);
      if(amounts.length!==labels.length||amounts.some(n=>!/^[-]?\d+(?:\.\d+)?$/.test(n)))continue;
      labels.forEach((y,i)=>{if(allowed.has(y))record(years[y]??={},key,Math.round(Number(amounts[i])*factor));});
    }
  }
  return years;
}

export function financialNotes(html,cik,doc,periods){
  if(!date.test(doc.period)||doc.reportedForm!=="10-K")return;
  const ends=new Set(periods.filter(d=>date.test(d)&&d<=doc.period).sort().slice(-3));
  const years=new Map();
  for(const d of ends){
    const y=d.slice(0,4);
    years.set(y,years.has(y)?null:d);
  }
  const notes=disclosures(html,years);
  const units=new Set(),contexts=new Map(),values=new Map();
  for(const [,tag,body] of html.matchAll(/<xbrli:unit\s([^>]+)>([\s\S]*?)<\/xbrli:unit>/gi))
    if(/^\s*<xbrli:measure>\s*iso4217:USD\s*<\/xbrli:measure>\s*$/i.test(body))units.add(attr(tag,"id"));
  if(!units.size)return;
  for(const [,tag,body] of html.matchAll(/<xbrli:context\s([^>]+)>([\s\S]*?)<\/xbrli:context>/gi)){
    if(+body.match(/<xbrli:identifier[^>]*>(\d+)/i)?.[1]!==+cik||/xbrldi:|xbrli:(?:scenario|segment)/i.test(body))continue;
    const instant=body.match(/<xbrli:instant>([\d-]+)/i)?.[1];
    const end=instant??body.match(/<xbrli:enddate>([\d-]+)/i)?.[1];
    if(!ends.has(end))continue;
    const span=(Date.parse(end)-Date.parse(body.match(/<xbrli:startdate>([\d-]+)/i)?.[1]))/86400000;
    if(!instant&&!(span>=345&&span<=378))continue;
    contexts.set(attr(tag,"id"),{end,instant});
  }
  const flow=/^(?:DepreciationDepletionAndAmortization|DepreciationAndAmortization|Depreciation|AmortizationOfIntangibleAssets|CapitalizedComputerSoftwareAmortization1)$/;
  const balance=/^(?:DebtLongtermAndShorttermCombinedAmount|DebtCurrent|ShortTermBorrowings|CommercialPaper|LinesOfCreditCurrent|LongTermDebt(?:Current|Noncurrent)?|LongTermDebtAndCapitalLeaseObligations(?:Current|Noncurrent|IncludingCurrentMaturities)?|CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents|RestrictedCashAndCashEquivalents|CashAndCashEquivalentsAtCarryingValue|CashCashEquivalentsAndShortTermInvestments|ShortTermInvestments|MarketableSecuritiesCurrent|AvailableForSaleSecuritiesCurrent|AvailableForSaleSecuritiesDebtSecuritiesCurrent)$/;
  for(const [,tag,body] of html.matchAll(/<ix:nonfraction\s([^>]+)>([\s\S]*?)<\/ix:nonfraction>/gi)){
    const ctx=contexts.get(attr(tag,"contextref"));
    if(!ctx||!units.has(attr(tag,"unitref"))||attr(tag,"sign")||/xsi:nil=["']true/i.test(tag))continue;
    const key=attr(tag,"name")?.match(/^us-gaap:(\w+)$/)?.[1];
    if(!(ctx.instant?balance:flow).test(key))continue;
    const raw=text(body).replaceAll(",","");
    const val=/^\d+(?:\.\d+)?$/.test(raw)?Number(raw):/zero|numdash/i.test(attr(tag,"format"))?0:NaN;
    const scale=Number(attr(tag,"scale")??0);
    if(!Number.isInteger(scale)||scale>12||scale<0)continue;
    if(!values.has(ctx.end))values.set(ctx.end,{});
    record(values.get(ctx.end),key,Math.round(val*10**scale));
  }
  const output={};
  for(const d of ends){
    const f=values.get(d)??{},y=d.slice(0,4),n=years.get(y)===d?notes[y]??{}:{};
    const current=f.LongTermDebtCurrent??f.LongTermDebtAndCapitalLeaseObligationsCurrent;
    const short=f.ShortTermBorrowings??f.CommercialPaper??f.LinesOfCreditCurrent;
    const due=f.DebtCurrent??(short!=null||current!=null?(short??0)+(current??0):undefined);
    const long=f.LongTermDebtNoncurrent??f.LongTermDebtAndCapitalLeaseObligationsNoncurrent??f.LongTermDebtAndCapitalLeaseObligations;
    const total=f.DebtLongtermAndShorttermCombinedAmount;
    const sum=long!=null||due!=null?(due??0)+(long??0):undefined;
    // LongTermDebt may already contain current maturities. Never add those twice.
    const inclusive=f.LongTermDebt??f.LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities;
    const debt=total??(long!=null&&due!=null?sum:n.noteDebt??(inclusive!=null?inclusive+(short??0):sum));
    const combined=f.CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents;
    const restricted=f.RestrictedCashAndCashEquivalents;
    const liquid=f.CashAndCashEquivalentsAtCarryingValue??(combined>=restricted?combined-restricted:undefined);
    const investments=f.ShortTermInvestments??f.MarketableSecuritiesCurrent??f.AvailableForSaleSecuritiesCurrent??f.AvailableForSaleSecuritiesDebtSecuritiesCurrent;
    const cash=f.CashCashEquivalentsAndShortTermInvestments??(liquid!=null?liquid+(investments??0):undefined);
    const amort=f.AmortizationOfIntangibleAssets??f.CapitalizedComputerSoftwareAmortization1;
    const da=f.DepreciationDepletionAndAmortization??f.DepreciationAndAmortization??n.da??(f.Depreciation+amort);
    const fields={ebitda:n.ebitda,adjusted:n.adjusted,da,debt,cash,combined,restricted,
      ...(total===debt?{reportedDebt:total}:{}),
      ...(sum===debt?{due,long}:{}),...(n.noteDebt===debt?{noteDebt:n.noteDebt}:{})};
    const row=Object.fromEntries(Object.entries(fields).filter(([,v])=>Number.isFinite(v)));
    if(Object.keys(row).length)output[d]=row;
  }
  return {accession:doc.accession_number,period:doc.period,years:output};
}
