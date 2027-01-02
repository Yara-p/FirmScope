// Use the first criterion as a stable identifier, independent of language or screen order.
// Each guide reads in the order an investor thinks: the idea, how the three checks
// build on each other, where the approach goes wrong, and what to look up next.
type Pair=readonly [en:string,zh:string];
type Check={asks:Pair;pass:Pair;miss:Pair};
export type Style="price"|"business"|"cash"|"safety";
export type Guide={style:Style;idea:Pair;how:Pair;trap:Pair;next:Pair;likes:Pair;doubts:Pair;suits:Pair;fix:Pair;tests:Record<string,Check>};
export const strategyGuide:Record<string,Guide>={
  pe:{style:"price",
    idea:["Pay less than the business is worth and let time close the gap. The return comes from buying well, not from fast growth.","用低于价值的价格买进，等价格慢慢回到合理水平。赚的是“买得便宜”的钱，不靠公司高速增长。"],
    how:["Start with profit, then check whether that profit is cash, then add the debt. A share that is cheap on all three is cheap for real. Cheap on profit alone often is not.","先看相对利润贵不贵，再看相对现金贵不贵，最后把债务也算进来。三关都便宜才是真便宜，只有利润那一关便宜往往靠不住。"],
    trap:["The value trap. A price looks low because profit is about to fall, so the share becomes expensive without moving.","价值陷阱：看着便宜，是因为利润马上要下滑。等利润掉下来，股价没动，估值却变贵了。"],
    next:["Ask why others are selling. If the cause is temporary, such as a weak cycle, the discount may be real. If customers are leaving for good, it is not.","弄清别人为什么卖。如果是行业低谷这类暂时原因，折价可能是真的；如果客户在永久流失，再便宜也不便宜。"],
    likes:["the price asked for its profit and cash is modest","相对利润和现金，现在的价格不高"],doubts:["the price already asks a lot for its profit and cash","相对利润和现金，现在的价格不便宜"],
    suits:["patient buyers who can hold through a dull period","有耐心、能忍受股价长期不动的人"],
    fix:["Only two things can fix this: a lower price, or profit and cash that catch up. Judge which is more likely before paying today’s price.","只有两条路能改善：股价回落，或者利润和现金追上来。先判断哪一个更可能发生，再决定要不要接受现在的价格。"],
    tests:{
      pe:{asks:["How much am I paying for profit?","为利润付了多少钱？"],pass:["Reasonable against profit","相对利润，价格合理"],miss:["Expensive against profit, so growth has to deliver","相对利润偏贵，要靠增长来兑现"]},
      pfcf:{asks:["How much am I paying for actual cash?","为真正到手的现金付了多少钱？"],pass:["Reasonable against cash","相对现金，价格合理"],miss:["Expensive against cash. Investment or unpaid invoices absorb the profit","相对现金偏贵，利润可能被投资或欠款占用"]},
      ev_ebitda:{asks:["Is it still cheap once debt is included?","把债务算进来还便宜吗？"],pass:["Still reasonable with debt included","算上债务，价格依然合理"],miss:["Debt pushes up the real price of the business","算上债务后，实际买价偏高"]}}},
  roic:{style:"business",
    idea:["Own businesses that earn far more on their money than it costs, and let profits compound inside the company.","买那些投一块钱能赚回很多的好公司，让利润在公司里不断滚大。赚的是公司自己成长的钱。"],
    how:["High return on capital says the business is special. A good operating margin says where that comes from. Cash conversion proves customers really paid.","资本回报高，说明生意好；营业利润率高，说明好在有定价权或效率；现金跟得上利润，说明钱真的收到了。"],
    trap:["Paying any price for quality. A wonderful company can still be a poor investment when the price assumes perfection.","好公司不等于好投资。如果股价已经按“完美”来定，稍有失望就会大跌。"],
    next:["Check whether new projects earn as much as old ones, and what stops a rival from copying the business.","看新项目能不能赚得和老项目一样多，再想想对手为什么抄不走它的生意。"],
    likes:["it earns well on the money it uses","它用钱赚钱的能力强"],doubts:["its returns or cash collection are not strong enough","它的赚钱效率或回款还不够强"],
    suits:["long-term owners who care more about the business than the entry price","打算长期持有、看重公司质地的人"],
    fix:["Look at whether the weakness is temporary. Compare with rivals: if they earn more from the same business, the problem is the company, not the industry.","看这个短板是暂时的还是长期的。和同行对比：同样的生意别人赚得更多，问题就在公司自己，而不是行业。"],
    tests:{
      roic:{asks:["Does invested money earn enough?","投进去的钱赚得够多吗？"],pass:["Invested money earns a strong return","投入的钱回报不错"],miss:["Invested money earns little. Growth may not create value","投入的钱回报偏低，扩张未必创造价值"]},
      operating_margin:{asks:["How much does each sale keep?","每笔生意能留下多少？"],pass:["Each sale leaves a healthy buffer","每笔生意留得住利润"],miss:["Thin cushion if costs rise","利润偏薄，成本一涨就吃紧"]},
      ocf_to_net_income:{asks:["Is the profit real cash?","利润是真金白银吗？"],pass:["Profit is backed by cash","利润有现金支撑"],miss:["Part of the profit has not been collected","有一部分利润还没收回来"]}}},
  peg:{style:"business",
    idea:["Accept a higher price for growth, but only as much as the growth can pay back.","愿意为增长多付一点钱，但只付增长撑得起的价格。赚的是“成长”加“没买贵”的钱。"],
    how:["Sales growth shows the market is expanding. Profit per share shows that owners benefit. PEG then asks whether the price already charges for all of it.","先看收入有没有变大，再看每股利润有没有跟上，最后用 PEG 看股价是不是已经把增长提前收费了。"],
    trap:["Treating the past as a promise. Growth slows as companies get bigger, and the price then falls twice: lower profit and a lower multiple.","把过去的增速当成承诺。公司越大越难快跑，一旦放慢，利润预期和估值会一起往下掉。"],
    next:["Look for what will drive the next few years: new products, new markets or only price increases and buybacks.","找出未来几年靠什么增长：新产品、新市场，还是只靠涨价和回购。"],
    likes:["growth is strong enough to justify the price","增长撑得起现在的价格"],doubts:["growth is too slow for the price","增长撑不起现在的价格"],
    suits:["investors who will follow results every quarter","愿意每季度跟踪业绩的人"],
    fix:["Look for a new source of growth that has already started to show in sales. Without one, do not pay a growth price.","找一找有没有新的增长来源，而且已经在收入里看得到。如果没有，就不要按成长股的价格买。"],
    tests:{
      peg:{asks:["Is the growth worth its price?","为增长付的价钱值吗？"],pass:["The price is fair for the growth achieved","和已有增速相比，价格合理"],miss:["The price runs ahead of growth","价格跑在了增长前面"]},
      eps_cagr_3y:{asks:["Is my share of profit growing?","每股利润在长吗？"],pass:["Each share earns clearly more than three years ago","每股利润比三年前明显更多"],miss:["Profit per share has hardly grown","每股利润增长偏慢"]},
      revenue_cagr_3y:{asks:["Is the business itself getting bigger?","生意本身在变大吗？"],pass:["The business is expanding","生意规模在扩大"],miss:["Sales are slow, so profit growth has limits","收入增长慢，利润增长早晚会碰到天花板"]}}},
  dividend_yield:{style:"cash",
    idea:["Get paid while you wait. The return comes from steady cash in hand rather than from selling at a higher price.","边持有边收钱。回报主要来自稳定的分红，不指望高价卖出。"],
    how:["Yield tells you how much you receive. Payout tells you whether profit can afford it. Cash coverage tells you whether it can last.","股息率告诉你能拿多少，支付率告诉你利润负担得起吗，现金覆盖告诉你能不能一直发下去。"],
    trap:["Chasing the highest yield. It is often high because the price fell, and the price fell because a cut is coming.","追最高的股息率。它高，常常是因为股价跌了；股价跌，常常是因为分红要砍。"],
    next:["Look at whether the dividend survived the last bad year, and how much debt falls due soon.","看上一个差年份有没有砍过分红，再看近期有多少债要还。"],
    likes:["it pays a worthwhile dividend it can afford","它给的分红不错，也付得起"],doubts:["the dividend is small or hard to sustain","分红太少，或者不够稳"],
    suits:["people who want regular income","想要稳定现金收入的人"],
    fix:["Find out where the money goes instead. Growth projects and buybacks can also reward you, but only if they earn more than you could.","看钱没拿来分红，是用去了哪里。投资新项目或回购也能回报你，前提是用得比你自己更有效。"],
    tests:{
      dividend_yield:{asks:["How much cash do I receive?","每年能拿到多少现金？"],pass:["The cash income is meaningful","现金回报可观"],miss:["Too little income to be the reason to own it","分红太少，不足以成为买入理由"]},
      payout_ratio:{asks:["Can profit afford it?","利润付得起吗？"],pass:["Profit covers it with room to spare","利润付得起，还有余地"],miss:["Most of the profit is paid out, leaving little room","利润大多拿去分了，余地很小"]},
      dividend_cover:{asks:["Can it last?","能一直发下去吗？"],pass:["Real cash pays the dividend","分红由真实现金支付"],miss:["Cash does not comfortably cover the dividend","现金覆盖不够从容"]}}},
  fcf_yield:{style:"cash",
    idea:["Ignore accounting profit and follow the cash an owner could actually take out.","不看账面利润，只看老板真正能拿走多少现金。"],
    how:["Yield compares the cash with the price, margin compares it with sales, and the debt ratio shows how quickly it could clear what is owed. Price, efficiency, safety.","同一笔现金看三次：和价格比，看买得值不值；和收入比，看效率高不高；和债务比，看还债快不快。"],
    trap:["All three checks use the same cash figure. One year of delayed investment makes all of them look good together.","三项用的是同一笔现金。只要有一年少花了投资的钱，三项会一起变好看，别当成三份独立证据。"],
    next:["Compare several years, and check whether spending on equipment fell below what the business needs.","多看几年，再查设备投入是不是低于正常需要。"],
    likes:["it leaves plenty of spare cash","它能留下充足的现金"],doubts:["little cash is left after investment for this price","扣掉投资后，剩下的现金撑不起这个价格"],
    suits:["investors who trust cash more than reported profit","更相信现金、不太相信账面利润的人"],
    fix:["Separate spending that keeps the business running from spending that expands it. Only the second can shrink later and release cash.","把“维持经营”的投入和“扩张”的投入分开。只有扩张的投入以后能降下来，把现金释放出来。"],
    tests:{
      fcf_yield:{asks:["Is the cash worth the price?","现金对得起价格吗？"],pass:["The price buys a fair amount of cash","这个价格能买到不少现金"],miss:["Little cash for the price, so you rely on growth","现金相对价格偏少，要靠增长弥补"]},
      fcf_margin:{asks:["How much of each sale becomes spare cash?","每笔收入能留下多少现金？"],pass:["Sales turn into spare cash efficiently","收入变现金的效率高"],miss:["Running and expanding the business uses most of the cash","经营和扩张用掉了大部分现金"]},
      fcf_to_debt:{asks:["How fast could it clear its debt?","还清债务要多久？"],pass:["Debt is light against yearly cash","和每年的现金相比，债务不重"],miss:["Debt would take a long time to clear","靠自己的现金还债会很慢"]}}},
  debt_to_ebitda:{style:"safety",
    idea:["First make sure the company survives a bad year. Limiting losses matters more than catching every gain.","先确保公司熬得过坏年份。少亏，比多赚更重要。"],
    how:["Leverage shows how much is owed, interest coverage shows whether profit can carry it, and the current ratio shows whether next year's bills can be paid.","先看欠得多不多，再看利润付利息轻不轻松，最后看一年内的账单付不付得出来。由远到近，检查三道防线。"],
    trap:["Safe is not the same as profitable. A debt-free company can still shrink. Banks and insurers need different tests altogether.","安全不等于能赚钱，没有负债的公司也可能慢慢萎缩。银行和保险要用另一套标准。"],
    next:["Find the year with the largest repayment and compare it with cash and unused bank credit.","找出还债最多的那一年，和手上现金、没用完的银行额度对比。"],
    likes:["it can take a hard year without outside help","遇到差年份，它自己撑得住"],doubts:["a hard year would put pressure on its finances","遇到差年份，它的资金会吃紧"],
    suits:["cautious investors and anyone worried about a recession","比较谨慎、担心经济变差的人"],
    fix:["Find the year with the largest repayment and compare it with cash and unused bank credit. If the gap is large, the next refinancing decides the story.","找出还债最多的那一年，和手上现金、没用完的银行额度对比。缺口很大的话，下一次续借就是关键。"],
    tests:{
      debt_to_ebitda:{asks:["Does it owe too much?","欠得多吗？"],pass:["Debt is moderate against earnings","和盈利相比，负债适中"],miss:["Debt is heavy against earnings","和盈利相比，负债偏重"]},
      interest_coverage:{asks:["Is interest easy to pay?","付利息轻松吗？"],pass:["Interest is easily covered","付利息很从容"],miss:["Interest takes a large part of profit","利息吃掉不少利润"]},
      current_ratio:{asks:["Can it pay next year's bills?","一年内的账单付得出吗？"],pass:["Near-term bills are covered with room","近期账单有足够的钱付"],miss:["Near-term bills leave a thin cushion","近期账单的缓冲偏薄"]}}}
};

// What it means when one kind of strategy approves and another objects.
const lessons:Record<string,Pair>={
  "business>price":["A good company and a good price are two separate questions. Here the business passes and the price does not, so time and patience matter more than speed. You could wait for a better entry, or accept that growth has to do the work.","好公司和好价格是两回事。现在是公司合格、价格不合格，所以不用急：可以等更好的买点，或者接受“必须靠增长消化估值”。"],
  "price>business":["Cheapness needs a reason. The price looks low while the business looks ordinary, which is how value traps begin. Find proof that profit will hold before treating it as a bargain.","便宜总有原因。价格低、生意却一般，这正是价值陷阱的开头。先找到利润能稳住的证据，再把它当成便宜货。"],
  "cash>price":["Cash is healthy, but buyers are already paying for it. You own a sound machine at a full price, so the return will mostly equal what the machine produces.","现金很健康，但大家已经为它付过钱了。相当于用足价买了一台好机器，以后的回报大致就是机器产出的钱。"],
  "price>cash":["Profit looks inexpensive but little of it reaches owners as cash. Trust the cash view until the company shows that investment is paying back.","按利润看便宜，真正到手的现金却不多。在公司证明投资有回报之前，先相信现金这一面。"],
  "business>cash":["The company earns well yet keeps little spare cash, usually because it is investing for growth. The question is whether that investment will pay, so follow returns on new projects rather than the dividend.","公司很会赚钱，剩下的现金却不多，通常是因为在为增长投资。关键是这些投资将来值不值，所以该盯新项目的回报，而不是分红。"],
  "cash>business":["It produces cash but shows little growth or efficiency. That suits income more than compounding, and the risk is a slow decline.","能产生现金，但增长或效率一般。更适合拿现金回报，不适合指望它越滚越大，要防的是慢慢走下坡。"],
  "business>safety":["Strong operations sit on a stretched balance sheet. Good years will look very good, and one bad year matters more than usual. Keep the position modest until debt falls.","生意很强，财务却绷得紧。好年份会特别好看，可一旦遇到坏年份，影响也会放大。债务降下来之前，仓位不宜太重。"],
  "safety>business":["It will survive, but survival alone does not earn a return. Ask what will make profit grow before buying safety.","它活得下去，但光活着不会带来回报。买“安全”之前，先问利润凭什么增长。"],
  "price>safety":["The discount may be payment for debt risk rather than a gift. Check repayment dates first, then the price.","这份便宜可能是在补偿债务风险，不是白送的。先查还款时间，再谈价格。"],
  "safety>price":["Safety has become popular and is priced accordingly. Protection from bankruptcy does not protect you from overpaying.","安全也会被买贵。不会倒闭，不代表你不会买贵。"],
  "cash>safety":["Cash arrives steadily but much of it already belongs to lenders. Watch whether debt falls each year.","现金来得稳，但不少已经属于债主。重点看债务是不是一年比一年少。"],
  "safety>cash":["The balance sheet is sound, yet spare cash is thin today. That is comfortable for a while, not forever.","家底稳，但眼下剩余现金不多。短期没问题，长期还得看现金能不能回来。"],
  same:["These strategies look at the same quality from different angles, so the disagreement is about one specific measure rather than the whole company. Check that measure first.","这两种策略看的是同一类特点，只是角度不同。分歧集中在个别指标上，不是对整家公司的否定，先把那个指标查清楚。"]
};
export const styleLesson=(good:string,weak:string)=>{
  const a=strategyGuide[good].style,b=strategyGuide[weak].style;
  return lessons[a===b?"same":a+">"+b];
};
