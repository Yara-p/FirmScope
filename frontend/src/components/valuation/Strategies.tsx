import { useTranslation } from "../../i18n/language";
import { useEffect, useState } from "react";
import { useInfoSet } from "../InfoExpand";
import { InfoButton } from "./Section";
import {
  createStrategy,
  deleteStrategy,
  fetchStrategyMeta,
  updateStrategy,
  type Criterion,
  type MetricOption,
  type StrategyRes,
} from "../../lib/valuation";

// 2 投资策略：英文名 + ⓘ（释义、理论依据、局限）；规则判断 ✓ / ~ / ✗，策略和阈值可编辑、可新增

const VERDICT_CLS: Record<StrategyRes["verdict"], string> = {
  match: "bg-up-soft text-up",
  partial: "bg-neutral-soft text-ink",
  mismatch: "bg-down-soft text-down",
  na: "bg-neutral-soft text-muted",
};
const MARK_CLS: Record<string, string> = { pass: "text-up", partial: "text-muted", fail: "text-down", na: "text-muted" };
const COMPARE_LABEL: Record<Criterion["compare"], string> = { value: "数值", industry: "对比行业", history: "5 年分位" };

/** 比率类阈值在输入框里用 %（history 分位也是 %） */
const usesPct = (c: Criterion, opts: MetricOption[]) =>
  c.compare === "history" || opts.find((o) => o.metric_id === c.metric)?.unit === "ratio";

function Editor({
  initial,
  opts,
  ops,
  onDone,
  onCancel,
}: {
  initial: { key: string | null; name: string; question: string; criteria: Criterion[]; builtin: boolean; customized: boolean };
  opts: MetricOption[];
  ops: string[];
  onDone: () => void;
  onCancel: () => void;
}) {
  const tr = useTranslation();
  const [name, setName] = useState(initial.name);
  const [question, setQuestion] = useState(initial.question);
  const [crit, setCrit] = useState<Criterion[]>(initial.criteria.map((c) => ({ ...c })));
  const [err, setErr] = useState<string | null>(null);
  const set = (i: number, patch: Partial<Criterion>) => setCrit(crit.map((c, j) => (j === i ? { ...c, ...patch } : c)));

  const save = () => {
    const body = { name, question, criteria: crit };
    (initial.key ? updateStrategy(initial.key, body) : createStrategy(body)).then(onDone).catch((e: Error) => setErr(e.message));
  };
  const remove = () => {
    if (!initial.key) return;
    deleteStrategy(initial.key).then(onDone).catch((e: Error) => setErr(e.message));
  };

  return (
    <div className="space-y-2 rounded-xl border border-good bg-card p-3 text-sm">
      <input value={name} onChange={(e) => setName(e.target.value)} placeholder={tr("策略名")} className="w-full rounded border border-line px-2 py-1" />
      <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={tr("核心问题")} className="w-full rounded border border-line px-2 py-1 text-xs" />
      {crit.map((c, i) => {
        const p = usesPct(c, opts);
        return (
          <div key={i} className="flex flex-wrap items-center gap-1 text-xs">
            <select value={c.metric} onChange={(e) => set(i, { metric: e.target.value })} className="max-w-[11rem] rounded border border-line px-1 py-0.5">
              {opts.map((o) => (
                <option key={o.metric_id} value={o.metric_id}>
                  {tr(o.name_en)}
                </option>
              ))}
            </select>
            <select value={c.compare} onChange={(e) => set(i, { compare: e.target.value as Criterion["compare"] })} className="rounded border border-line px-1 py-0.5">
              {(Object.keys(COMPARE_LABEL) as Criterion["compare"][]).map((k) => (
                <option key={k} value={k}>
                  {COMPARE_LABEL[k]}
                </option>
              ))}
            </select>
            <select value={c.op} onChange={(e) => set(i, { op: e.target.value })} className="rounded border border-line px-1 py-0.5">
              {ops.map((o) => (
                <option key={o}>{o}</option>
              ))}
            </select>
            {c.compare === "industry" ? (
              <span className="text-muted">{tr("行业值")}</span>
            ) : (
              <span className="flex items-center gap-0.5">
                <input
                  type="number"
                  step="any"
                  value={c.threshold === null ? "" : p ? +(c.threshold * 100).toFixed(4) : c.threshold}
                  onChange={(e) => set(i, { threshold: e.target.value === "" ? null : Number(e.target.value) / (p ? 100 : 1) })}
                  className="num w-20 rounded border border-line px-1 py-0.5 text-right"
                />
                {p && <span className="text-muted">%</span>}
              </span>
            )}
            <button type="button" onClick={() => setCrit(crit.filter((_, j) => j !== i))} className="text-muted hover:text-down" title={tr("删除规则")}>
              ✕
            </button>
          </div>
        );
      })}
      <button
        type="button"
        onClick={() => setCrit([...crit, { metric: opts[0]?.metric_id ?? "roic", op: ">=", compare: "value", threshold: 0, note: "" }])}
        className="text-xs text-good hover:underline"
      >
        {tr("+ 规则")}
      </button>
      {err && <div className="text-xs text-down">{err}</div>}
      <div className="flex gap-2 pt-1 text-xs">
        <button type="button" onClick={save} className="rounded bg-good px-3 py-1 text-white">
          {tr("保存")}
        </button>
        <button type="button" onClick={onCancel} className="rounded border border-line px-3 py-1">
          {tr("取消")}
        </button>
        {initial.key && initial.customized && (
          <button type="button" onClick={remove} className="ml-auto rounded px-2 py-1 text-muted hover:text-down">
            {tr(initial.builtin ? "恢复默认" : "删除策略")}
          </button>
        )}
      </div>
    </div>
  );
}

export default function Strategies({ items, onChanged }: { items: StrategyRes[]; onChanged: () => void }) {
  const tr = useTranslation();
  const [meta, setMeta] = useState<{ metrics: MetricOption[]; ops: string[] } | null>(null);
  const [editing, setEditing] = useState<string | null>(null); // key 或 "__new"
  const info = useInfoSet();

  useEffect(() => {
    if (editing && !meta) fetchStrategyMeta().then(setMeta).catch(() => setMeta({ metrics: [], ops: [">=", "<=", ">", "<"] }));
  }, [editing, meta]);

  const done = () => {
    setEditing(null);
    onChanged();
  };

  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {items.map((s) =>
          editing === s.key && meta ? (
            <Editor key={s.key} initial={s} opts={meta.metrics} ops={meta.ops} onDone={done} onCancel={() => setEditing(null)} />
          ) : (
            <div key={s.key} className="space-y-2 rounded-xl border border-line bg-card p-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-medium">
                    {s.name}
                    {(s.description || s.theory) && (
                      <InfoButton open={info.isOpen(s.key)} onClick={() => info.toggle(s.key)} title={tr("策略释义与理论")} />
                    )}
                    {s.customized && <span className="ml-1 text-[10px] text-muted">{tr(s.builtin ? "已修改" : "自定义")}</span>}
                  </div>
                  <div className="text-xs text-muted">
                    {s.name_zh && <span className="mr-1">{s.name_zh} ·</span>}
                    {s.question}
                  </div>
                </div>
                <span className={`shrink-0 rounded px-2 py-0.5 text-xs font-medium ${VERDICT_CLS[s.verdict]}`}>{s.verdict_label}</span>
              </div>
              {info.isOpen(s.key) && (
                <div className="space-y-1 rounded-lg bg-good-soft/30 p-2 text-xs leading-relaxed">
                  {s.description && (
                    <div>
                      <span className="text-muted">{tr("释义：")}</span>
                      {s.description}
                    </div>
                  )}
                  {s.theory && (
                    <div>
                      <span className="text-muted">{tr("理论：")}</span>
                      {s.theory}
                    </div>
                  )}
                  {s.caveat && (
                    <div>
                      <span className="text-muted">{tr("局限：")}</span>
                      {s.caveat}
                    </div>
                  )}
                </div>
              )}
              {s.reasoning && <div className="rounded-lg bg-neutral-soft/70 p-2 text-xs leading-relaxed">{s.reasoning}</div>}
              <ul className="space-y-1.5 text-xs">
                {s.results.map((r, i) => (
                  <li key={i} className="flex gap-1.5" title={r.note || undefined}>
                    <span className={`w-3 shrink-0 font-bold ${MARK_CLS[r.status]}`}>{r.mark}</span>
                    <span>
                      <span className={r.status === "na" ? "text-muted" : ""}>{tr(r.text ?? `${r.name_en}：暂无（${r.unavailable_reason}）`)}</span>
                      {r.explain && <span className="mt-0.5 block leading-relaxed text-ink/70">{r.explain}</span>}
                    </span>
                  </li>
                ))}
              </ul>
              <div className="flex items-center justify-end gap-2 text-[11px] text-muted">
                <button type="button" onClick={() => setEditing(s.key)} className="shrink-0 hover:text-good">
                  {tr("编辑")}
                </button>
              </div>
            </div>
          ),
        )}
        {editing === "__new" && meta && (
          <Editor
            initial={{ key: null, name: "", question: "", criteria: [], builtin: false, customized: false }}
            opts={meta.metrics}
            ops={meta.ops}
            onDone={done}
            onCancel={() => setEditing(null)}
          />
        )}
      </div>
      {editing !== "__new" && (
        <button type="button" onClick={() => setEditing("__new")} className="text-xs text-good hover:underline">
          {tr("+ 新增策略")}
        </button>
      )}
    </div>
  );
}
