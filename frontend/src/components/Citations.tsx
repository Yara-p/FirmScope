import type { Citation } from "../lib/research";

// LLM 输出的出处（SPEC 原则 2）：申报、Item、段落号。出处仍入库可追溯；
// 用户 2026-12-03：界面不放引用链接，只保留页头“最新申报”一个跳转。

export function citationLabel(c: Citation): string {
  const fy = c.fiscal_year ? ` FY${c.fiscal_year}` : ` ${c.filing_date}`;
  const para = c.paragraph ? ` · 第 ${c.paragraph} 段` : "";
  return `${c.form}${fy} · ${c.item_label}${para}`;
}

/** 展开式的完整出处列表（模块底部 / 详情中使用） */
export function CitationList({ citations }: { citations: Citation[] }) {
  return (
    <ul className="space-y-0.5 text-xs">
      {citations.map((c, i) => (
        <li key={`${c.accession}-${c.paragraph ?? i}`}>
          <span>{citationLabel(c)}</span>
          {c.value && <span className="ml-1 text-muted">{c.value}</span>}
        </li>
      ))}
    </ul>
  );
}
