import { useTranslation } from "../i18n/language";
import { type ReactNode } from "react";
import { InfoScopeProvider, useInfoOpen, useInfoScope } from "./InfoExpand";
import { InfoButton } from "./valuation/Section";

// tab 内模块：编号排列；数据来源收在标题旁的 ⓘ 里（用户 2026-12-06：隐藏所有“数据来源”“依据出处”，点 ⓘ 才显示）
export default function Module({
  index,
  title,
  source,
  children,
}: {
  index: number;
  title: string;
  source?: string;
  children: ReactNode;
}) {
  const scope = useInfoScope();
  return (
    <InfoScopeProvider value={scope.value}>
    <section className="space-y-3" data-module={title}>
      <div>
        <div className="flex flex-wrap items-center gap-x-1 gap-y-1">
          <h2 className="text-base font-bold">
            <span className="fs-idx">
            {index}
            <span className="sr-only"> ·</span>
          </span>
            {title}
          </h2>
          {source && <SourceInfo source={source} />}
          <span className="ml-auto">{scope.toggle}</span>
        </div>
      </div>
      {children}
    </section>
    </InfoScopeProvider>
  );
}

function SourceInfo({ source }: { source: string }) {
  const tr = useTranslation();
  const [open, toggle] = useInfoOpen();
  return (
    <>
      <InfoButton open={open} onClick={toggle} title={tr("数据来源")} />
      {open && <div className="basis-full text-xs text-muted">{tr("数据来源：")}{source}</div>}
    </>
  );
}
