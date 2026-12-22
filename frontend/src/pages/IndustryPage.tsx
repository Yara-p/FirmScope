import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import FavoriteButton from "../components/FavoriteButton";
import IndustryView from "../components/industry/IndustryView";
import { fetchIndustry, type IndustryPageData } from "../lib/industry";

// 独立行业页（SPEC 8.4）：不高亮任何公司
export default function IndustryPage() {
  const { industryId = "" } = useParams();
  const [state, setState] = useState<{ id: string; data: IndustryPageData | null; error: string | null }>({
    id: "",
    data: null,
    error: null,
  });

  useEffect(() => {
    let alive = true;
    fetchIndustry(industryId)
      .then((data) => alive && setState({ id: industryId, data, error: null }))
      .catch((e: Error) => alive && setState({ id: industryId, data: null, error: e.message }));
    return () => {
      alive = false;
    };
  }, [industryId]);

  const d = state.id === industryId ? state.data : null;

  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <Link to="/" className="text-sm text-muted hover:text-ink">
          ← 返回
        </Link>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="text-xl font-bold">{d?.industry.name ?? industryId}</h1>
          {d && <FavoriteButton kind="industry" itemKey={d.industry.name} initial={d.favorite} />}
        </div>
        {d && (
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
            {d.industry.sector && <span>{d.industry.sector}</span>}
            <span>美国公司 {d.industry.member_count} 家</span>
            {d.context.qfr && <span>QFR 对应：{d.context.qfr}</span>}
          </div>
        )}
      </div>
      {state.error && state.id === industryId ? (
        <div role="alert" className="rounded-lg border border-bad bg-bad-soft p-4 text-sm text-bad">
          无法加载行业：{state.error}
        </div>
      ) : d ? (
        <IndustryView d={d} />
      ) : (
        <div className="text-sm text-muted">加载中…</div>
      )}
    </div>
  );
}
