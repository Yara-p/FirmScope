// Use the first criterion as a stable identifier, independent of language or screen order.
export const strategyGuide:Record<string,[string,string,string,string]>={
  pe:[
    "Start with normal earnings across a cycle. P/E prices the profit attributable to shareholders. P/FCF checks how much of that profit survives reinvestment. EV/EBITDA includes the financing burden in the purchase price.",
    "先估计公司在一个完整周期中通常能赚多少。市盈率看买入股东利润的成本，市现率看维持经营后能留下多少现金。企业价值与 EBITDA 之比再把净债务计入收购成本。",
    "Low P/E with high P/FCF calls for a reconciliation of profit to cash. If both look cheap but EV/EBITDA is high, look for debt coming due. Check whether weakening demand has permanently reduced normal profit.",
    "若市盈率低而市现率高，检查利润有没有变成现金。若两者都低，企业价值倍数却高，要查净债务和再融资。再判断需求萎缩是否已永久压低正常利润，防止落入价值陷阱。"
  ],
  roic:[
    "Look for a business able to reinvest repeatedly above its funding cost. ROIC measures the return on capital committed, operating margin shows how much each sale earns, and cash conversion checks whether customers have actually paid.",
    "该策略寻找能把利润持续投入高回报项目的公司。投入资本回报率衡量钱投进去后赚多少，营业利润率衡量每笔销售的盈利空间，经营现金流与净利润之比检验收益能否兑现。",
    "Strong returns with weak cash collection warrant a look at customer credit and inventory. Compare new projects with older ones. A business can be excellent while its share price already assumes exceptional growth.",
    "回报率高而回款弱时，核查客户账期和存货。成熟项目表现好，也要看新项目能否维持同等回报。最后用估值检验当前价格是否已提前计入过高的增长。"
  ],
  peg:[
    "Look for earnings growth backed by a larger business. Read sales growth first, then EPS growth, then PEG to see how much the price asks for that growth. Both growth measures cover three annual intervals.",
    "先看营收三年复合增速，确认业务规模是否扩大。再看每股收益三年复合增速，判断股东有没有受益。最后用 PEG 衡量今天的价格为这份增长付出了多大代价。",
    "When EPS outruns sales, identify margin improvements, buybacks or a low starting year. Try a slower pace consistent with orders and capacity. A turnaround from losses cannot be ranked reliably by PEG.",
    "每股收益远快于营收时，拆开看利润率改善、回购及低基数。再根据订单和产能把增速调低重算。刚扭亏的企业缺少稳定盈利基数，PEG 往往无法有效比较。"
  ],
  dividend_yield:[
    "Start with the income a share price buys. Then compare dividends with earnings to see what remains for reinvestment. Check free cash coverage to see whether cash after investment actually pays the dividend.",
    "先看每投入 100 元按过去派息能收到多少。再用股利支付率看利润还剩多少可供再投资，最后用自由现金流覆盖倍数判断扣除资本开支后是否有足够现金支付股息。",
    "High yield with thin cash coverage deserves extra scrutiny. Remove special payments and compare three years of recurring cash with distributions. Check refinancing needs and the next declared dividend.",
    "高股息率配合低现金覆盖时尤其要谨慎。剔除特别股息，比较三年累计自由现金流与累计分红，再看近期还债需求和下一次已公告股息。"
  ],
  fcf_yield:[
    "View the same free cash flow from three angles. Yield compares it with the purchase price, margin with sales and debt coverage with borrowed funds. Together these test price, operating efficiency and financial flexibility.",
    "从三个角度看同一笔自由现金流。与市值比较看买入成本，与营收比较看销售能留下多少现金，与债务比较看有多少还款余地。这三项分别回答价格、经营效率和资金弹性问题。",
    "All three tests share a numerator. A single delayed project can flatter them together. Recompute using normal replacement spending and check whether inventory reductions can recur.",
    "三项指标共用分子，一次推迟投资就可能让它们同时变好。用正常设备更新支出重算，并确认去库存释放的现金能否持续，避免把三项达标当作三份独立证据。"
  ],
  debt_to_ebitda:[
    "Assess whether the firm could get through a downturn. Debt relative to EBITDA measures leverage, interest coverage tests recurring financing costs and the current ratio checks bills due within a year.",
    "重点判断经营下行时公司能否维持周转。总债务与 EBITDA 之比看长期杠杆，利息保障倍数看经常性利息负担，流动比率看一年内能否按时付款。",
    "Low debt can coexist with a near-term cash shortage. Compare available cash and committed credit with the maturity schedule. Banks and insurers require sector-specific capital and liquidity measures.",
    "总负债不高也可能遇到集中到期。把可用现金和已承诺信贷额度与各期还款表逐笔对照。银行和保险公司应另查监管资本、流动性及偿付能力指标。"
  ]
};
