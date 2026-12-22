export default function Placeholder({ title, stage }: { title: string; stage: number }) {
  return (
    <section className="rounded-lg border border-dashed border-line bg-card p-6 text-sm text-muted">
      <div className="font-medium text-ink">{title}</div>
      <div className="mt-1">将在阶段 {stage} 实现。</div>
    </section>
  );
}
