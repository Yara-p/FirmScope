import { useTranslation } from "../../i18n/language";
import { useInfoOpen } from "../InfoExpand";
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";
import { fmtCredit, TONE_CLS, type CreditCard } from "../../lib/credit";
import { InfoButton } from "../valuation/Section";

// 信用指标卡片：数值 + 档位（规则，来自 credit_explain.yaml）+ 近几个财年走势；ⓘ：是什么 → 高 / 低 → 公式和口径

function Mini({ card }: { card: CreditCard }) {
  const tr = useTranslation();
  const pts = card.history.filter((h) => h.value !== null);
  if (pts.length < 2) return null;
  const up = (pts[pts.length - 1].value as number) >= (pts[0].value as number);
  return (
    <div className="h-10">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={card.history} margin={{ top: 4, right: 4, bottom: 2, left: 4 }}>
          <YAxis hide domain={["auto", "auto"]} />
          <Tooltip
            cursor={false}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as CreditCard["history"][number];
              return (
                <div className="rounded border border-line bg-card px-2 py-1 text-xs shadow-sm">
                  <span className="text-muted">{p.label}{tr("：")}</span>
                  <span className="num">{fmtCredit(p.value, card.unit)}</span>
                </div>
              );
            }}
          />
          <Line
            type="linear"
            dataKey="value"
            stroke={up ? "var(--color-up)" : "var(--color-down)"}
            strokeWidth={1.5}
            dot={false}
            isAnimationActive={false}
            connectNulls={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function Card({ c }: { c: CreditCard }) {
  const tr = useTranslation();
  const [open, toggleOpen] = useInfoOpen();
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-card p-3">
      <div className="flex items-center gap-1 text-xs text-muted">
        <span className="truncate">{tr(c.name_en)}</span>
        <span className="ml-auto">
          <InfoButton open={open} onClick={toggleOpen} />
        </span>
      </div>
      {c.value === null ? (
        <div className="text-sm text-muted">{tr("暂无：")}{tr(c.unavailable_reason)}</div>
      ) : (
        <div className="flex items-baseline gap-2">
          <span className="num text-lg font-semibold">{fmtCredit(c.value, c.unit)}</span>
          {c.band && <span className={`text-xs font-medium ${TONE_CLS[c.band.tone]}`}>{tr(c.band.label)}</span>}
        </div>
      )}
      {c.period && <div className="text-[11px] text-muted">{c.period}</div>}
      <Mini card={c} />
      {open && (
        <div className="space-y-1 border-t border-line pt-2 text-xs leading-relaxed">
          {c.explain.what && <p>{c.explain.what}</p>}
          {c.explain.high && <p className="text-muted">{tr("高：")}{c.explain.high}</p>}
          {c.explain.low && <p className="text-muted">{tr("低：")}{c.explain.low}</p>}
          {c.band && <p>{tr("现在：")}{c.band.means}</p>}
          <p className="text-muted">{tr("公式：")}{tr(c.formula)}</p>
          {c.note && <p className="text-muted">{c.note}</p>}
        </div>
      )}
    </div>
  );
}

export default function CreditCards({ cards }: { cards: CreditCard[] }) {
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      {cards.map((c) => (
        <Card key={c.metric_id} c={c} />
      ))}
    </div>
  );
}
