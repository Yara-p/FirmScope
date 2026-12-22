import { useTranslation } from "../../i18n/language";
import { type ReactNode } from "react";
import { InfoScopeProvider, useInfoOpen, useInfoScope } from "../InfoExpand";
import type { SectionInfo } from "../../lib/valuation";

// 估值&投资 tab 的板块标题：编号 + 标题 + ⓘ（用了什么数据 / 怎么用 / 得到什么 / 怎么看），数据来源都收在 ⓘ 里

const PARTS: { key: keyof SectionInfo; label: string }[] = [
  { key: "data", label: "用了什么数据" },
  { key: "method", label: "怎么用" },
  { key: "result", label: "得到什么" },
  { key: "read", label: "怎么看" },
];

export function InfoButton({ open, onClick, title = "说明" }: { open: boolean; onClick: () => void; title?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-expanded={open}
      title={title}
      className={`rounded px-1 text-xs ${open ? "text-good" : "text-muted hover:text-good"}`}
    >
      ⓘ
    </button>
  );
}

export default function Section({
  index,
  title,
  info,
  actions,
  children,
}: {
  index: number;
  title: string;
  info?: SectionInfo;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const scope = useInfoScope();
  return (
    <InfoScopeProvider value={scope.value}>
      <SectionBody index={index} title={title} info={info} actions={actions} toggle={scope.toggle}>
        {children}
      </SectionBody>
    </InfoScopeProvider>
  );
}

function SectionBody({
  index,
  title,
  info,
  actions,
  toggle,
  children,
}: {
  index: number;
  title: string;
  info?: SectionInfo;
  actions?: ReactNode;
  toggle: ReactNode;
  children: ReactNode;
}) {
  const tr = useTranslation();
  const [open, setOpenToggle] = useInfoOpen();
  return (
    <section className="space-y-3" data-module={title}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <h2 className="text-base font-bold">
          <span className="fs-idx">
            {index}
            <span className="sr-only"> ·</span>
          </span>
          {title}
        </h2>
        {info && <InfoButton open={open} onClick={setOpenToggle} title={tr("板块说明")} />}
        <div className="ml-auto flex items-center gap-3">
          {actions}
          {toggle}
        </div>
      </div>
      {open && info && (
        <div className="grid gap-3 rounded-xl border border-good/30 bg-good-soft/30 p-3 text-xs sm:grid-cols-2">
          {PARTS.map((p) =>
            info[p.key].length ? (
              <div key={p.key}>
                <div className="mb-0.5 font-medium text-ink">{tr(p.label)}</div>
                <ul className="list-disc space-y-0.5 pl-4 leading-relaxed text-ink/80">
                  {info[p.key].map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
              </div>
            ) : null,
          )}
        </div>
      )}
      {children}
    </section>
  );
}
