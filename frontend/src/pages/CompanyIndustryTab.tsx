import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import IndustryView from "../components/industry/IndustryView";
import { fetchCompanyIndustry, type IndustryPageData } from "../lib/industry";

// 公司页“行业”tab：公司所在 Damodaran 行业，高亮本公司
export default function CompanyIndustryTab({ ticker }: { ticker: string }) {
  const tr = useTranslation();
  const [state, setState] = useState<{ ticker: string; data: IndustryPageData | null; error: string | null }>({
    ticker: "",
    data: null,
    error: null,
  });

  useEffect(() => {
    let alive = true;
    fetchCompanyIndustry(ticker)
      .then((r) => {
        if (!alive) return;
        if ("industry" in r) setState({ ticker, data: r, error: null });
        else setState({ ticker, data: null, error: r.unavailable_reason });
      })
      .catch((e: Error) => alive && setState({ ticker, data: null, error: e.message }));
    return () => {
      alive = false;
    };
  }, [ticker]);

  if (state.ticker !== ticker) return <div className="text-sm text-muted">{tr("加载中…")}</div>;
  if (state.error) {
    return <div className="rounded-lg border border-dashed border-line p-4 text-sm text-muted">{tr("暂无数据：")}{state.error}</div>;
  }
  const d = state.data!;
  return (
    <div className="space-y-4">
      <div className="text-sm">
        {tr("行业：")}
        <Link to={`/industry/${d.industry.slug}`} className="font-medium text-good hover:underline">
          {d.industry.name}
        </Link>
        <span className="ml-2 text-xs text-muted">{tr("（Damodaran 分类")}{tr(d.context.qfr ? `；QFR 对应 ${d.context.qfr}` : "")}{tr("）")}</span>
      </div>
      <IndustryView d={d} />
    </div>
  );
}
