// Each explanation follows the same test id as its live result, even after editing a threshold.
type Pair=readonly [string,string];
type Lesson={fit:Pair;example:Pair;review:Pair};
export const lessons:Record<string,Lesson>={
  pe:{
    fit:["Use for profitable businesses with comparable peers. Estimate normal earnings over a full business cycle first. For commodity producers, start with mid-cycle selling prices. For banks the enterprise multiple is a poor fit because funding is part of operations.",
      "适合有稳定盈利、能找到可比同行的企业。先用一个完整景气周期估算正常盈利。资源企业尤其要用周期中段的售价重算。银行借款本身就用于经营，企业价值倍数很难直接套用。"],
    example:["At $60 per share and $4 EPS, P/E is 15×. A disposal gain contributed $1.50 per share. Removing it leaves $2.50, so the same price costs 24× recurring earnings. At the illustrative 20× limit that implies $50, before any safety margin.",
      "假设股价 60 元，每股收益 4 元，市盈率为 15 倍。其中卖厂一次赚了每股 1.5 元。扣掉后每股只赚 2.5 元，同一股价对应 24 倍。按示例上限 20 倍折算为 50 元，还没留安全边际。"],
    review:["Check gains on disposals in the income statement, then reconcile profit to operating cash. Revisit the thesis if volume keeps falling after peers recover, or maintenance investment consumes most of the apparent discount.",
      "先查利润表的资产处置收益，再用现金流量表核对利润是否收回。若同行复苏后公司销量仍在下降，或者维持生产就要花掉大部分现金，应重估正常盈利和折价。"]},
  roic:{
    fit:["For businesses reinvesting profits for several years, ask how much extra operating profit each new investment generates. Compare like-for-like accounting for leases, acquisitions and research costs.",
      "适合能连续多年把利润投入新项目的公司。重点看新增投入能多赚多少。对比同行时，要先弄清租赁、收购商誉和研发费用各自如何入账。"],
    example:["A business earns 15 after tax on 100 of capital. Investing another 50 lifts profit to 18. Overall ROIC still looks healthy at 18 ÷ 150 = 12%, yet the new investment earns just 3 ÷ 50 = 6%. At an assumed 9% cost of capital the expansion falls short.",
      "原来投入 100 元，税后营业利润 15 元。再投入 50 元，利润升到 18 元。按期末资本简算，整体回报率仍有 18 ÷ 150 = 12%，但新项目只赚 3 ÷ 50 = 6%。若资本成本为 9%，这次扩张就没有赚回资金成本。"],
    review:["Read segment margins and compare receivables with sales growth. If margins rise after cutting research while cash collection slows, check product launches and pricing before treating that improvement as durable.",
      "看分部利润率，再比较应收款和收入增速。如果削减研发后利润率升高，回款却变慢，要查新品进度和售价能否维持，再判断改善能持续多久。"]},
  peg:{
    fit:["Works best with positive, comparable starting and ending earnings. Use a multi-year operating plan to test whether the historical growth rate could continue. A rebound from a very small base distorts PEG.",
      "适合期初和期末都盈利、且口径一致的成长企业。要结合未来几年的订单、产能和市场空间判断历史增速能否延续。刚扭亏或起点很低时，历史增速容易失真。"],
    example:["At 24× earnings and 20% annual EPS growth, historical PEG is 24 ÷ 20 = 1.2. If growth slows to 12% and the multiple stays at 24×, the scenario PEG reaches 2. To stay at 1.5 with 12% growth the multiple would need to be 18× or lower.",
      "市盈率 24 倍，每股收益年增 20%，历史 PEG 为 24 ÷ 20 = 1.2。若未来增速放缓到 12%，估值仍为 24 倍，情景 PEG 就升至 2。按 1.5 的示例上限倒推，12% 增速只能支撑 18 倍或更低的市盈率。"],
    review:["Separate volume and pricing from acquisitions and currency in management’s discussion. Compare diluted share counts. If buybacks account for most EPS growth while orders weaken, rebuild the case using slower growth.",
      "查管理层讨论中销量、提价、并购和汇率各自贡献了多少，再核对稀释股数。如果增长主要来自回购缩股，订单却走弱，就用更低的增速重算。"]},
  dividend_yield:{
    fit:["Useful for mature cash-generating businesses with regular payments. Review an entire downturn and separate special dividends. Property trusts often need a cash measure that adjusts for property depreciation.",
      "适合有稳定现金流、定期分红的成熟公司。至少回看一次行业低谷，剔除特别股息。房地产信托受物业折旧影响较大，通常还要看扣除维护支出后的可分配现金。"],
    example:["Annual dividends of 3 on a 75 share price yield 4%. EPS of 5 gives a 60% payout. Free cash flow of 3.90 per share covers that dividend 1.3×. If cash flow falls 30%, 2.73 covers only 0.91× and 0.27 per share must come from elsewhere.",
      "股价 75 元，年分红 3 元，股息率为 4%。每股赚 5 元，支付率为 60%。每股自由现金流 3.9 元，覆盖 1.3 倍。若现金流少三成，只剩 2.73 元，覆盖降到 0.91 倍，每股还差 0.27 元。"],
    review:["Compare dividends paid with free cash flow over several years. Check debt maturities and restrictions on payouts. A cash shortfall during one project deserves a different response from recurring borrowing to fund distributions.",
      "逐年比较现金流量表中的实际派息和自由现金流，再查借款附注中的还款安排及分红限制。区分大型项目造成的短期缺口和连续借钱分红，后者意味着派息更难维持。"]},
  fcf_yield:{
    fit:["Useful when capital spending is identifiable. Average over an equipment replacement cycle and estimate the cost of maintaining current output. Rapid expansion can depress cash flow before a project earns revenue.",
      "适合能辨认资本开支的实业公司。按设备更新周期取平均，并估算维持现有产能必须花多少钱。扩张期项目还没贡献收入，现金流可能暂时偏弱。"],
    example:["Operating cash of 80 less investment of 20 leaves 60. On a market value of 1,000, sales of 500 and debt of 250 the tests read 6%, 12% and 24%. Restoring 25 of deferred maintenance reduces cash to 35 and all three fall to 3.5%, 7% and 14%.",
      "经营现金流 80，资本开支 20，剩下 60。若市值 1,000、营收 500、债务 250，三项分别为 6%、12%、24%。把推迟的 25 元设备更新补回后只剩 35，三项同时掉到 3.5%、7%、14%。"],
    review:["Trace changes in inventory, supplier payments and customer advances in the cash flow statement. Compare equipment purchases with management’s spending plans. Reassess if the apparent surplus disappears once payment terms return to normal.",
      "在现金流量表里追踪库存、应付账款和客户预付款，再把设备采购额与管理层预算对照。如果恢复正常付款周期后现金盈余就消失，应重新估算可持续现金流。"]},
  debt_to_ebitda:{
    fit:["Use for non-financial borrowers exposed to refinancing or cyclical demand. Start with the next 12 months of bills, then inspect the largest maturity over the following years. A strong balance sheet alone says little about the price paid.",
      "适合有再融资需求或受周期影响的非金融企业。先看未来 12 个月要付多少钱，再查之后几年的还债高峰。即使偿债能力强，仍需独立判断买入价格。"],
    example:["Debt of 300 and EBITDA of 120 give 2.5× leverage. A 25% EBITDA decline raises it to 3.33×. If operating profit falls from 80 to 60 and refinancing lifts interest from 16 to 24, interest cover drops from 5× to 2.5×.",
      "债务 300，EBITDA 为 120，杠杆为 2.5 倍。若 EBITDA 下滑 25%，杠杆就升到 3.33 倍。若营业利润同时从 80 降至 60，再融资让利息从 16 增至 24，利息保障倍数就从 5 倍降至 2.5 倍。"],
    review:["Match maturities to unrestricted cash, expected collections and undrawn committed facilities. Read covenant definitions in the debt note. Recheck liquidity if a covenant breach could accelerate repayments or block a credit line.",
      "把到期表逐笔对照非受限现金、预计回款和已承诺未提款额度。查看借款附注中的违约条款。若触线会导致提前还款或额度被冻结，就要重新估算可用流动性。"]}
};

export const reasons:Record<string,Pair>={
  pe:["20× buys 5 of annual earnings per 100 paid. Remove disposal gains before comparing peers.","花 100 元对应约 5 元年利润。先剔除处置收益，再和同行比较。"],
  pfcf:["20× also implies a 5% cash yield. A much higher multiple than P/E calls for a check of working capital and equipment spending.","20 倍对应 5% 的现金收益率。若远高于市盈率，查利润是否被库存、应收款或设备投入占用。"],
  ev_ebitda:["12× prices each unit of pre-depreciation earnings at 12 including net debt. Compare capital intensity before relying on the apparent discount.","计入净债务后，每 1 元折旧摊销前盈利最多付 12 元。折旧高的企业还要扣除维持设备的开支才能比较。"],
  roic:["10 per 100 invested creates value only if the firm’s cost of capital is below 10%. Check returns on new projects.","每投入 100 元赚 10 元税后营业利润。资金成本若高于 10%，刚达标仍不足以创造价值。"],
  operating_margin:["15 of operating profit on 100 of sales provides a buffer against cost increases. Thin-margin retailers may compensate with fast turnover.","每卖 100 元留下 15 元营业利润，可缓冲成本上涨。薄利零售商可能靠周转速度弥补低利润率。"],
  ocf_to_net_income:["One unit of operating cash per unit of profit tests collection. Watch for temporary boosts from slower supplier payments.","每赚 1 元至少收到 1 元经营现金。延迟给供应商付款也能暂时达标，需连续几年核对。"],
  peg:["At 10% EPS growth, 1.5 permits 15× earnings. Recalculate with slower growth to gauge how much optimism the price needs.","每股收益增长 10% 时，1.5 对应最高 15 倍市盈率。试着调低增速，检验估值有多依赖乐观假设。"],
  eps_cagr_3y:["10% compounded for three years adds roughly 33% per share. Check how much came from fewer shares.","年增 10% 连续三年累计约增 33%。核对股数下降贡献了多少。"],
  revenue_cagr_3y:["8% annually adds about 26% in three years. Weak sales with strong EPS often warrants a review of costs and buybacks.","每年增 8%，三年累计约增 26%。若营收跟不上每股收益，查降本和回购还能持续多久。"],
  dividend_yield:["3 of annual dividends per 100 of market value measures current income. Check whether a price collapse or a special payout inflated it.","每 100 元市值对应 3 元年股息。查清股价大跌或一次性特别分红是否抬高了收益率。"],
  payout_ratio:["Paying out 75 of 100 in profit retains 25 for other needs. Negative earnings make this comparison unreliable.","赚 100 元最多分出 75 元，至少保留 25 元用于其他需要。亏损时支付率失去参考意义。"],
  dividend_cover:["Cash of 120 against dividends of 100 leaves 20. A cash decline of just over one sixth consumes the cushion.","现金 120 元、分红 100 元，结余 20 元。现金流只要下滑超过六分之一，就需要动用其他资金。"],
  fcf_yield:["4 of free cash flow per 100 paid equals 25× free cash flow. Check whether the cash is available to shareholders after repayments.","每 100 元市值产生 4 元自由现金流，相当于 25 倍市现率。还本后能留给股东的可能更少。"],
  fcf_margin:["10 of each 100 of sales remains after investment. Check if a one-time inventory drawdown lifted it.","每卖 100 元，在资本开支后剩下 10 元。查是否靠一次性清库存回笼资金。"],
  fcf_to_debt:["20 per 100 of debt implies five years to repay only if cash flow stays flat and all of it goes to debt.","每 100 元债务对应 20 元年自由现金流。只有现金流不变且全部用于还本，才相当于五年还清。"],
  debt_to_ebitda:["Three times annual EBITDA is a leverage yardstick. Interest, taxes and replacement spending make actual repayment slower.","债务最多为年 EBITDA 的 3 倍。还需付息、缴税和更新设备，不能当成三年就能还清。"],
  interest_coverage:["Four units of operating profit per unit of interest leave a 75% profit decline before cover reaches 1× at fixed interest.","营业利润为利息的 4 倍时，假设利息固定，利润下滑 75% 就只够付息。"],
  current_ratio:["150 of current assets against 100 due leaves a nominal cushion of 50. Discount slow inventory and overdue receivables.","150 元流动资产对应 100 元流动负债，账面缓冲 50 元。滞销存货和逾期应收款要折价再算。"]
};
