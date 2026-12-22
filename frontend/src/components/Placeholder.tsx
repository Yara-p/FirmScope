import { useTranslation } from "../i18n/language";
export default function Placeholder({ title, stage }: { title: string; stage: number }) {
  const tr = useTranslation();
  return (
    <section className="rounded-lg border border-dashed border-line bg-card p-6 text-sm text-muted">
      <div className="font-medium text-ink">{title}</div>
      <div className="mt-1">{tr("将在阶段")} {stage} {tr("实现。")}</div>
    </section>
  );
}
