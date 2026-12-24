import { useTranslation } from "../../i18n/language";
import type { MdnaEntry, Strategy } from "../../lib/research";
import { useMetricLabel } from "../../lib/names";
import { Expandable, ExpandScope } from "./Expand";

// 未来战略（SPEC 8.3-6）：MD&A 中的战略重点、展望。
// 用户 2026-12-03：归纳成编号短语，原文没有的不显示；默认只显示标题，点击展开描述；
// 每条标出预计影响的指标和方向（原文明确 / 推断分开标）。

const ARROW: Record<string, string> = { increase: "↑", decrease: "↓", uncertain: "?" };
const ARROW_WORD: Record<string, string> = { increase: "↑ 上升", decrease: "↓ 下降", uncertain: "方向不确定" };
const TONE: Record<string, string> = {
  increase: "bg-up-soft text-up",
  decrease: "bg-down-soft text-down",
  uncertain: "bg-neutral-soft text-muted",
};

type Impact = NonNullable<MdnaEntry["impacts"]>[number];

function ImpactChips({ impacts }: { impacts: Impact[] }) {
  const tr = useTranslation();
  const metricLabel = useMetricLabel();
  if (impacts.length === 0) return null;
  return (
    <span className="mt-0.5 flex shrink-0 flex-wrap justify-end gap-1">
      {impacts.map((m) => (
        <span
          key={m.metric_ref}
          title={tr(m.basis === "inferred" ? "推断" : "原文明确")}
          className={`whitespace-nowrap rounded px-1 py-px text-[10px] ${TONE[m.direction]} ${
            m.basis === "inferred" ? "border border-dashed border-current/40" : ""
          }`}
        >
          {tr("预计")} {metricLabel(m.metric_ref) ?? m.metric_ref} {ARROW[m.direction]}
        </span>
      ))}
    </span>
  );
}

function ImpactNotes({ impacts }: { impacts: Impact[] }) {
  const tr = useTranslation();
  const metricLabel = useMetricLabel();
  return (
    <>
      {impacts.map((m) => (
        <div key={m.metric_ref} className="mt-1.5 rounded bg-page/60 px-2 py-1 text-xs leading-5">
          <div className="font-medium text-ink">
            {tr("预计")} {metricLabel(m.metric_ref) ?? m.metric_ref} {ARROW_WORD[m.direction]}
            <span className="ml-1 font-normal text-muted">
              · {tr(m.basis === "inferred" ? "根据原文推断" : "原文明确")}
              {m.note && ` · ${m.note}`}
            </span>
          </div>
          {m.reason && <div>{tr("理由：")}{m.reason}</div>}
        </div>
      ))}
    </>
  );
}

function Numbered({ items, headText, detail }: {
  items: MdnaEntry[];
  headText: (e: MdnaEntry) => string;
  detail: (e: MdnaEntry) => string | null;
}) {
  return (
    <ol className="space-y-1 text-sm">
      {items.map((e, i) => {
        const impacts = e.impacts ?? [];
        const d = detail(e);
        return (
          <li key={e.seq} className="flex gap-2">
            <span className="num w-4 shrink-0 text-right text-xs leading-5 text-muted">{i + 1}</span>
            <Expandable
              className="min-w-0 flex-1"
              head={() => (
                <span className="flex items-start justify-between gap-2">
                  <span className="font-medium">{headText(e)}</span>
                  <ImpactChips impacts={impacts} />
                </span>
              )}
              body={
                d || impacts.length ? (
                  <>
                    {d && <div>{d}</div>}
                    <ImpactNotes impacts={impacts} />
                  </>
                ) : null
              }
            />
          </li>
        );
      })}
    </ol>
  );
}

export default function StrategyModule({ strategy, outlookTitle }: { strategy: Strategy; outlookTitle?:string }) {
  const tr = useTranslation();
  return (
    <ExpandScope>
      {(toggle) => (
        <div className="space-y-3">
          <div className="-mb-1 flex justify-end">{toggle}</div>
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            {strategy.priorities.length > 0 && (
              <div className="rounded-lg border border-line bg-card p-4">
                <h3 className="mb-2 text-sm font-bold">{tr("战略重点")}</h3>
                <Numbered
                  items={strategy.priorities}
                  headText={(e) => e.title ?? e.detail ?? ""}
                  detail={(e) => (e.title && e.detail ? e.detail : null)}
                />
              </div>
            )}
            {strategy.outlook.length > 0 && (
              <div className="rounded-lg border border-line bg-card p-4">
                <h3 className="mb-2 text-sm font-bold">{outlookTitle??tr("展望")}</h3>
                <Numbered
                  items={strategy.outlook}
                  headText={(e) => e.statement ?? ""}
                  detail={(e) => e.detail ?? (e.horizon && e.horizon !== "未说明" ? tr("期限：")+e.horizon : null)}
                />
              </div>
            )}
          </div>
          {[...strategy.priorities,...strategy.outlook].some(e=>e.impacts?.length) && <p className="text-[11px] text-muted">
            {tr("“预计”标签：↑ 可能上升，↓ 可能下降；虚线框为根据原文推断，实线为原文明确；点开条目看理由。")}
          </p>}
        </div>
      )}
    </ExpandScope>
  );
}
