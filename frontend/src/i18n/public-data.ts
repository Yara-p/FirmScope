import type { Language } from "./language";

// Short display names for the featured issuers. Keep the SEC name available
// for identification and always use the ticker/CIK for lookups and links.
export const aliases:Record<string,string>={
  MSFT:"微软",AAPL:"苹果",NVDA:"英伟达",CHTR:"特许通信",TSLA:"特斯拉",GOOGL:"谷歌母公司 Alphabet",
  GOOG:"谷歌母公司 Alphabet",AMZN:"亚马逊",META:"Meta 平台",AMD:"超威半导体",NFLX:"奈飞",
  AVGO:"博通",COST:"开市客",WMT:"沃尔玛",ORCL:"甲骨文",INTC:"英特尔",ADBE:"奥多比",
  CRM:"赛富时",QCOM:"高通",TXN:"德州仪器",MU:"美光科技",IBM:"国际商业机器",CSCO:"思科",
  PLTR:"帕兰蒂尔",NOW:"ServiceNow",PANW:"派拓网络",CRWD:"众击",SNOW:"Snowflake",
  UBER:"优步",ABNB:"爱彼迎",DIS:"迪士尼",NKE:"耐克",SBUX:"星巴克",MCD:"麦当劳",KO:"可口可乐",
  PEP:"百事公司",PG:"宝洁",HD:"家得宝",TGT:"塔吉特",LOW:"劳氏",LULU:"露露乐蒙",CMG:"奇波雷",
  BKNG:"缤客控股",MAR:"万豪国际",CMCSA:"康卡斯特",T:"美国电话电报",VZ:"威瑞森",TMUS:"T-Mobile 美国",
  CVX:"雪佛龙",COP:"康菲石油",CAT:"卡特彼勒",DE:"迪尔",F:"福特汽车",GM:"通用汽车",BA:"波音",
  LMT:"洛克希德·马丁",GE:"通用电气航空",HON:"霍尼韦尔",RTX:"雷神技术",UNP:"联合太平洋铁路",
  UPS:"联合包裹",FDX:"联邦快递",WM:"美国废物管理",LIN:"林德",NEE:"新纪元能源",JNJ:"强生",
  LLY:"礼来",PFE:"辉瑞",MRK:"默沙东",ABBV:"艾伯维",AMGN:"安进",GILD:"吉利德科学",
  ISRG:"直觉外科",UNH:"联合健康",CVS:"西维斯健康",V:"维萨",MA:"万事达卡",PYPL:"贝宝",
  AXP:"美国运通",JPM:"摩根大通","BRK-B":"伯克希尔·哈撒韦","BRK-A":"伯克希尔·哈撒韦",
};

export function companyName(symbol:string,original:string,lang:Language){
  return lang==="zh" && Object.hasOwn(aliases,symbol) ? aliases[symbol] : original;
}

const debtTerms:Record<string,string>={
  "fixed-rate":"固定利率","floating-rate":"浮动利率","fixed rate":"固定利率","floating rate":"浮动利率",
  "commercial paper":"商业票据","credit facilities":"信贷额度","credit facility":"信贷额度",
  "senior":"优先","seniors":"优先债券","unsecured":"无担保","secured":"有担保",
  "junior":"次级","subordinated":"次级","debentures":"债券","bonds":"债券","bond":"债券",
  "notes":"票据","note":"票据","due":"到期","maturing":"到期","matured":"已到期","term loan":"定期贷款",
  "convertible":"可转换","exchangeable":"可交换","mortgage":"抵押","principal":"本金","payable":"应付",
  "asset-backed":"资产支持","finance leases":"融资租赁","lease liabilities":"租赁负债",
  "automotive":"汽车","energy":"能源","debt":"债务","instrument":"工具","obligations":"债务",
  "green":"绿色","series":"系列","tranche":"分期","long-term":"长期","short-term":"短期",
  "medium-term":"中期","borrowings":"借款","variable":"浮动","issued in":"发行于","and":"及",
  "euro":"欧元","sterling":"英镑","swiss franc":"瑞士法郎","denominated":"计价","dollar":"美元",
  "billion":"十亿","million":"百万","other":"其他","currencies":"币种","corporate":"公司",
  "january":"1月","february":"2月","march":"3月","april":"4月","may":"5月","june":"6月",
  "februray":"2月","februrary":"2月","jan":"1月","apr":"4月","jun":"6月",
  "july":"7月","august":"8月","september":"9月","october":"10月","november":"11月","december":"12月",
};
const debtPattern=new RegExp("\\b(?:"+Object.keys(debtTerms).join("|")+")\\b","gi");

// Preserve coupons, amounts, dates and currency symbols. Never pass a localized
// instrument description into the price or yield calculations.
export function instrumentName(name:string,language:Language){
  if(language!=="zh") return name;
  return name.replace(/^(\d{4}) Issuance of (.+)$/i,"$1年发行 $2")
    .replace(/\b(due|maturing) ([a-z]+) (\d{1,2}), (\d{4})/gi,
      (text,_,month,day,year)=>debtTerms[month.toLowerCase()]?.endsWith("月")
        ? year+"年"+debtTerms[month.toLowerCase()]+day+"日到期" : text)
    .replace(/\b([A-Za-z]+) (\d{4})\b/g,(text,month,year)=>
      debtTerms[month.toLowerCase()]?.endsWith("月") ? year+"年"+debtTerms[month.toLowerCase()] : text)
    .replace(/\b(?:due|maturing) (\d{4})(?!\d)(年\d+月)?/gi,(_,year,month)=>year+(month||"年")+"到期")
    .replace(debtPattern,term=>debtTerms[term.toLowerCase()])
    .replace(/(\d+(?:\.\d+)?) 十亿/g,(_,n)=>Number((Number(n)*10).toFixed(6))+"亿");
}
