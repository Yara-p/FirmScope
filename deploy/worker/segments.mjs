// Inline US GAAP and IFRS fallback for newly filed reports before the nightly Python
// parser runs. Only a single, reconciling annual single-currency breakdown is admissible.
function attr(tag,key){
  return new RegExp("\\b"+key+"\\s*=\\s*[\"']([^\"']+)[\"']","i").exec(tag)?.[1];
}
export function annualSegments(html,cik,doc){
  const units=new Map();
  for(const [,tag,body] of html.matchAll(/<xbrli:unit\s([^>]+)>([\s\S]*?)<\/xbrli:unit>/gi)){
    const code=body.trim().match(/^<xbrli:measure>\s*iso4217:([A-Z]{3})\s*<\/xbrli:measure>$/i)?.[1];
    if(code&&(code==="USD"||["20-F","40-F"].includes(doc.reportedForm)))units.set(attr(tag,"id"),code);
  }
  const contexts=new Map();
  for(const [,tag,body] of html.matchAll(/<xbrli:context\s([^>]+)>([\s\S]*?)<\/xbrli:context>/gi)){
    if(+body.match(/<xbrli:identifier[^>]*>(\d+)/i)?.[1]!==+cik||/xbrldi:typedmember|xbrli:scenario/i.test(body))continue;
    const start=body.match(/<xbrli:startdate>([\d-]+)/i)?.[1],end=body.match(/<xbrli:enddate>([\d-]+)/i)?.[1];
    const days=(Date.parse(end)-Date.parse(start))/86400000,lag=(Date.parse(doc.filing_date)-Date.parse(end))/86400000;
    if(!(days>=345&&days<=378&&lag>=0&&lag<300)||doc.period&&end!==doc.period)continue;
    const dims=[...body.matchAll(/<xbrldi:explicitmember\s([^>]+)>\s*([^<\s]+)/gi)].map(([,t,m])=>[attr(t,"dimension"),m]);
    const rest=dims.filter(([d,m])=>!(
      d==="srt:ConsolidationItemsAxis"&&m==="us-gaap:OperatingSegmentsMember"||
      d==="ifrs-full:SegmentConsolidationItemsAxis"&&m==="ifrs-full:OperatingSegmentsMember"));
    const [axis,member]=rest[0]??[];
    const kind=!dims.length?"company":rest.length!==1?null:["srt:ProductOrServiceAxis","ifrs-full:ProductsAndServicesAxis"].includes(axis)?"product":
      ["us-gaap:StatementBusinessSegmentsAxis","ifrs-full:SegmentsAxis"].includes(axis)||axis==="srt:ConsolidationItemsAxis"&&member==="us-gaap:CorporateNonSegmentMember"?"segment":null;
    if(kind)contexts.set(attr(tag,"id"),{period:end+"/"+start,kind,member:member??""});
  }
  const periods=new Map(),contracts=new Map();
  for(const [,tag,raw] of html.matchAll(/<ix:nonfraction\s([^>]+)>([\s\S]*?)<\/ix:nonfraction>/gi)){
    const field=attr(tag,"name");
    if(!/^(?:ifrs-full:(?:Revenue|RevenueFromContractsWithCustomers|RevenueFromRenderingOfTelecommunicationServices)|us-gaap:(?:Revenues|RevenueFromContractWithCustomer(?:Excluding|Including)AssessedTax|SalesRevenueNet|OperatingIncomeLoss))$/.test(field))continue;
    const ctx=contexts.get(attr(tag,"contextref"));
    const currency=units.get(attr(tag,"unitref"));
    if(!ctx||!currency)continue;
    const scale=Number(attr(tag,"scale")??0),sign=attr(tag,"sign"),n=raw.replace(/,/g,"").trim();
    if(!/^\d+(\.\d+)?$/.test(n)||!Number.isInteger(scale)||scale< -6||scale>12||sign&&sign!=="-")continue;
    const value=Number(n)*10**scale*(sign?-1:1);
    if(Math.abs(value)>=1e16)continue;
    const bucket=ctx.period+"/"+currency;
    // Some equity-method businesses are shown gross with an offset in the
    // management table. Preserve the separate external contract-sales series.
    if(field==="ifrs-full:RevenueFromContractsWithCustomers"&&ctx.kind==="segment"){
      const series=contracts.get(bucket)??new Map();
      const prev=series.get(ctx.member);
      series.set(ctx.member,{...ctx,currency,revenue:prev&&prev.revenue!==value?NaN:value});
      contracts.set(bucket,series);
    }
    const rows=periods.get(bucket)??new Map(),key=ctx.kind+"/"+ctx.member;
    const row=rows.get(key)??{...ctx,currency},measure=field==="us-gaap:OperatingIncomeLoss"?"profit":"revenue";
    row[measure]=row[measure]===undefined||row[measure]===value?value:NaN;
    rows.set(key,row);periods.set(bucket,rows);
  }
  const available=[...periods.keys()].filter(k=>periods.get(k).get("company/")?.revenue>0).sort();
  const period=available.at(-1),data=periods.get(period);
  if(available.length>1&&available.at(-2).slice(0,21)===period.slice(0,21))return [];
  const company=data?.get("company/"),sales=company?.revenue;
  if(!(sales>0))return [];
  return ["segment","product"].flatMap(axis=>{
    let rows=[...data.values()].filter(r=>r.kind===axis&&r.member!=="ifrs-full:ReportableSegmentsMember"&&r.revenue>=0).sort((a,b)=>b.revenue-a.revenue);
    const contractsForPeriod=contracts.get(period);
    if(axis==="segment"&&contractsForPeriod?.get("ifrs-full:ReportableSegmentsMember")?.revenue===sales){
      const parts=[...contractsForPeriod.values()].filter(r=>r.member!=="ifrs-full:ReportableSegmentsMember");
      if(parts.length>=2&&parts.every(r=>r.revenue>=0)&&parts.reduce((sum,r)=>sum+r.revenue,0)===sales)rows=parts;
    }
    // A product subtotal may also be disaggregated in a separate note.
    // Keep the largest complete set from one actual table. Never search
    // arbitrary numeric subsets that coincidentally sum to the total.
    if(rows.length>=3&&rows.reduce((a,r)=>a+r.revenue,0)>sales*1.001){
      const matches=[];
      for(const [table] of html.matchAll(/<table\b[^>]*>[\s\S]*?<\/table>/gi)){
        const members=new Set();
        for(const [,tag] of table.matchAll(/<ix:nonfraction\s([^>]+)>/gi)){
          const c=contexts.get(attr(tag,"contextref"));
          if(c?.kind===axis&&c.period===company.period&&units.get(attr(tag,"unitref"))===company.currency&&/Revenue|SalesRevenueNet/.test(attr(tag,"name")))members.add(c.member);
        }
        // Collapse only explicit, contiguous subtotals printed immediately
        // after their component rows in this table.
        const sub=[];
        for(const member of members){
          const current=rows.find(r=>r.member===member);
          if(!current)continue;
          let sum=0;
          for(let i=sub.length-1;i>=0;i--){
            sum+=sub[i].revenue;
            if(sum>current.revenue)break;
            if(sum>0&&sum===current.revenue&&sub.length-i>=2){sub.splice(i);break;}
          }
          sub.push(current);
        }
        if(sub.length>=2&&Math.abs(sub.reduce((a,r)=>a+r.revenue,0)-sales)<=sales*.001)matches.push(sub);
      }
      rows=matches.sort((a,b)=>b.length-a.length)[0]??[];
    }
    if(rows.length<2||Math.abs(rows.reduce((a,r)=>a+r.revenue,0)-sales)>sales*.001)return [];
    const profit=Number.isFinite(company.profit)&&rows.every(r=>Number.isFinite(r.profit));
    return [{axis,currency:company.currency,end:period.slice(0,10),measure:profit?"operating":"revenue",sales,total:profit?company.profit:sales,
      rows:rows.map(r=>({member:r.member,revenue:r.revenue,...(profit?{profit:r.profit}:{}),
        name:r.member==="us-gaap:CorporateNonSegmentMember"?"Other and unallocated":/^country:[A-Z]{2}$/.test(r.member)?new Intl.DisplayNames("en",{type:"region"}).of(r.member.slice(8)):r.member.split(":").pop()
          .replace(/(?:Segment|ProductLine)?Member$/,"").replace(/([a-z0-9])([A-Z])/g,"$1 $2").replace(/^Footjoy /,"FootJoy ")}))}];
  });
}

// Recover unrestricted cash only when both parts are disclosed in the same
// annual filing. Never treat missing restricted cash as zero.
export function cashBridge(html,cik,period){
  const usd=new Set(),contexts=new Set(),facts=new Map();
  for(const [,tag,body] of html.matchAll(/<xbrli:unit\s([^>]+)>([\s\S]*?)<\/xbrli:unit>/gi))
    if(/^\s*<xbrli:measure>\s*iso4217:USD\s*<\/xbrli:measure>\s*$/i.test(body))usd.add(attr(tag,"id"));
  for(const [,tag,body] of html.matchAll(/<xbrli:context\s([^>]+)>([\s\S]*?)<\/xbrli:context>/gi)){
    if(+body.match(/<xbrli:identifier[^>]*>(\d+)/i)?.[1]!==+cik||/xbrldi:|xbrli:(?:scenario|segment)/i.test(body))continue;
    if(period&&body.match(/<xbrli:instant>([\d-]+)/i)?.[1]===period)contexts.add(attr(tag,"id"));
  }
  for(const [,tag,raw] of html.matchAll(/<ix:nonfraction\s([^>]+)>([\s\S]*?)<\/ix:nonfraction>/gi)){
    const name=attr(tag,"name");
    if(!["us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents","us-gaap:RestrictedCashAndCashEquivalents"].includes(name))continue;
    if(!contexts.has(attr(tag,"contextref"))||!usd.has(attr(tag,"unitref"))||attr(tag,"sign"))continue;
    const scale=Number(attr(tag,"scale")??0);
    if(!/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$/.test(raw.trim())||!Number.isInteger(scale)||scale<0||scale>12)continue;
    const value=Number(raw.replaceAll(",",""))*10**scale;
    const key=name.startsWith("us-gaap:Restricted")?"restricted":"combined";
    facts.set(key,facts.has(key)&&facts.get(key)!==value?NaN:value);
  }
  const combined=facts.get("combined"),restricted=facts.get("restricted");
  if(combined>=restricted&&restricted>=0&&combined<1e16)return {period,combined,restricted};
}
