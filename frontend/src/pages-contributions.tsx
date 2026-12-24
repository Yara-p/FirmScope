import {useTranslation} from "./i18n/language";
import {hint, pct, useLabels} from "./pages-common";
import {formatMoney} from "./lib/format";

type Unit={name:string;member:string;revenue:number;profit?:number;derived?:boolean};
export type ContributionGroup={
  axis:"product"|"segment";end:string;measure:"operating"|"gross"|"revenue";
  sales:number;total:number;rows:Unit[];
};

const money=(v:number)=>Math.abs(v)<1e6?v.toLocaleString("en-US",{style:"currency",currency:"USD",maximumFractionDigits:0}):formatMoney(v);

function Breakdown({group:g}:{group:ContributionGroup}){
  const t=useLabels(),tr=useTranslation();
  const profit=g.measure!=="revenue";
  const by=g.axis==="product"?t("Products and services","产品与服务"):t("Business segments","业务分部");
  const measure=g.measure==="operating"?t("Operating income","营业利润"):t("Gross profit","毛利润");
  const residual=g.total-g.rows.reduce((n,x)=>n+(x.profit??x.revenue),0);
  const salesGap=g.sales-g.rows.reduce((n,x)=>n+x.revenue,0);
  const cell="px-2 py-2 text-right align-top tabular-nums";
  const share=(v:number,d:number)=>d>0?pct(v/d):"—";
  const split=(v:number,d:number)=><><div>{money(v)}</div><div className={"text-xs "+(v<0?"text-down":"text-muted")}>{share(v,d)}</div></>;
  return <section className="min-w-0 rounded-lg border border-line bg-card p-3" data-testid="profit-breakdown">
    <h4 className="flex flex-wrap items-baseline justify-between gap-1 text-sm font-semibold">
      {by}<span className="text-xs font-normal text-muted">10-K · {g.end}</span>
    </h4>
    <div className="mt-2 overflow-x-auto">
      <table className="w-full text-xs sm:text-sm">
        <thead className="bg-neutral-soft text-[11px] text-muted"><tr>
          <th className="p-2 text-left">{g.axis==="segment"?t("Segment","分部"):t("Category","类别")}</th>
          <th className={cell}>{t("Revenue","营收")}<br/>{t("% of total","占比")}</th>
          {profit&&<><th className={cell}>{measure}<br/>{t("% of total","贡献占比")}</th><th className={cell}>{g.measure==="gross"?t("Gross margin","毛利率"):t("Operating margin","营业利润率")}</th></>}
        </tr></thead>
        <tbody className="divide-y divide-line">
          {g.rows.map(x=><tr key={x.member}>
            <th scope="row" title={x.member} className="py-2 pr-1 text-left font-medium [overflow-wrap:anywhere]">{tr(x.name)}</th>
            <td className={cell}>{split(x.revenue,g.sales)}</td>
            {profit&&x.profit!=null&&<><td className={cell}>{split(x.profit,g.total)}</td><td className={cell}>{share(x.profit,x.revenue)}</td></>}
          </tr>)}
          {(Math.abs(residual)>.5||Math.abs(salesGap)>.5)&&<tr className="text-muted">
            <th className="py-2 text-left font-normal">{t("Reconciliation","合并调整")}</th>
            <td className={cell}>{salesGap?split(salesGap,g.sales):"—"}</td>
            {profit&&<><td className={cell}>{split(residual,g.total)}</td><td className={cell}>—</td></>}
          </tr>}
          <tr className="font-semibold"><th scope="row" className="py-2 text-left">{t("Company total","公司合计")}</th>
            <td className={cell}>{money(g.sales)}</td>
            {profit&&<><td className={cell}>{money(g.total)}</td><td className={cell}>{share(g.total,g.sales)}</td></>}
          </tr>
        </tbody>
      </table>
    </div>
    <p className={hint+" mt-1"}>
      {!profit?t("A matching profit breakdown is unavailable.","暂无相同口径的利润明细。"):
       g.total<=0?t("Profit shares are omitted when the company total is zero or negative.","公司合计利润为零或负数时不计算利润占比。"):
       t("Profit share uses the consolidated total. Losses reduce the total.","各项利润占合并利润的比例，亏损会抵减合计利润。")}
      {g.rows.some(x=>x.derived)&&t(" Gross profit is calculated from revenue less cost of sales."," 毛利润由营业收入减去营业成本计算。")}
      {Math.abs(residual)>.5&&t(" Reconciliation is the difference between the company total and the listed rows."," 合并调整为公司合计与各行之和的差额。")}
    </p>
  </section>;
}

export default function Contributions({groups}:{groups:ContributionGroup[]}){
  const t=useLabels();
  if(!groups.length)return null;
  return <div id="profile-contributions" className="space-y-2">
    <h3 className="text-sm font-semibold">{t("Revenue and profit contribution","营收及利润贡献")}</h3>
    {groups.length>1&&<p className={hint}>{t("Each table breaks down the same business. Read the tables separately.","以下各表按不同口径拆分同一家公司的数据，不可相加。")}</p>}
    <div className={"grid items-start gap-3 "+(groups.length>1?"xl:grid-cols-2":"")}>
      {groups.map(group=><Breakdown key={group.axis} group={group}/>)}
    </div>
  </div>;
}
