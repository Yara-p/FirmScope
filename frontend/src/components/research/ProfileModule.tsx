import { useTranslation } from "../../i18n/language";
import type { Cited, Profile } from "../../lib/research";
import { Expandable, ExpandScope } from "./Expand";

// 公司画像（SPEC 8.3-1）。用户 2026-12-03：极简短语、编号列表、不重复、原文没有就不显示；
// 不显示出处链接（引用仍入库，可追溯）。编号短语直接显示，有 detail 的条目点击展开具体说明。

const LISTS: { key: keyof Profile; label: string }[] = [
  { key: "revenue_model", label: "怎么赚钱" },
  { key: "customers", label: "客户" },
  { key: "channels", label: "渠道" },
  { key: "moat", label: "竞争优势" },
  { key: "growth_focus", label: "增长方向" },
  { key: "key_dependencies", label: "关键依赖" },
];

function Chips({ label, items }: { label: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div className="flex flex-wrap items-baseline gap-1.5">
      <span className="min-w-10 shrink-0 text-xs text-muted">{label}</span>
      {items.map((t) => (
        <span key={t} className="rounded-full bg-neutral-soft px-2.5 py-0.5 text-xs">
          {t}
        </span>
      ))}
    </div>
  );
}

function NumberedList({ label, items }: { label: string; items: Cited[] }) {
  return (
    <div className="rounded-md bg-page/60 p-3">
      <div className="mb-1.5 text-xs font-medium text-muted">{label}</div>
      <ol className="space-y-1 text-sm">
        {items.map((t, i) => (
          <li key={i} className="flex gap-2">
            <span className="num w-4 shrink-0 text-right text-xs leading-5 text-muted">{i + 1}</span>
            <Expandable className="min-w-0 flex-1" head={() => <span>{t.text}</span>} body={t.detail?.trim() || null} />
          </li>
        ))}
      </ol>
    </div>
  );
}

const texts = (xs: Cited[] | undefined) => (xs ?? []).map((x) => x.text).filter(Boolean);

type ListGroup = {label:string;items:Cited[]};

export default function ProfileModule({ profile, extra = [], offerings }: { profile: Profile; extra?: ListGroup[]; offerings?:ListGroup }) {
  const tr = useTranslation();
  const lists = LISTS.map(({ key, label }) => ({
    label,
    items: ((profile[key] as Cited[]) ?? []).filter((x) => x.text),
  })).filter(
    (l) => l.items.length > 0,
  );
  if(offerings?.items.length) lists.splice(1, 0, offerings);
  lists.push(...extra.filter(group=>group.items.length));
  const competitors: Cited[] = profile.competitors.map((c) => ({ text: c.name, detail: c.area, citations: [] }));
  if (competitors.length > 0) lists.push({ label: "点名的竞争对手", items: competitors });

  return (
    <ExpandScope>
      {(toggle) => (
    <div className="space-y-4 rounded-lg border border-line bg-card p-4">
      <div className="flex items-start justify-between gap-3">
        {profile.tagline.detail ? <Expandable className="min-w-0 text-[15px] font-medium leading-7" head={() => profile.tagline.text} body={profile.tagline.detail}/> : profile.tagline.text && <p className="text-[15px] font-medium leading-7">{profile.tagline.text}</p>}
        {lists.some((l) => l.items.some((x) => x.detail)) && <span className="shrink-0 pt-1">{toggle}</span>}
      </div>

      <div className="space-y-1.5">
        <Chips label={tr("产品")} items={texts(profile.products)} />
        <Chips label={tr("服务")} items={texts(profile.services)} />
      </div>

      {lists.length > 0 && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {lists.map((l) => (
            <NumberedList key={l.label} label={tr(l.label)} items={l.items} />
          ))}
        </div>
      )}

    </div>
      )}
    </ExpandScope>
  );
}
