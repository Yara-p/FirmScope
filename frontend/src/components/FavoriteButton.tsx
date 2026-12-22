import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { fetchFavorite, setFavorite, type FavKind } from "../lib/industry";

// 收藏（公司 / 行业），主页和公司页通过后端同一张表同步
export default function FavoriteButton({
  kind,
  itemKey,
  initial,
  onChange,
}: {
  kind: FavKind;
  itemKey: string;
  initial?: boolean;
  onChange?: (on: boolean) => void;
}) {
  const tr = useTranslation();
  const [on, setOn] = useState<boolean | null>(initial ?? null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (initial !== undefined) {
      setOn(initial);
      return;
    }
    let alive = true;
    fetchFavorite(kind, itemKey).then((r) => alive && setOn(r.favorite), () => alive && setOn(false));
    return () => {
      alive = false;
    };
  }, [kind, itemKey, initial]);

  const toggle = async () => {
    if (on === null || busy) return;
    setBusy(true);
    try {
      const r = await setFavorite(kind, itemKey, !on);
      setOn(r.favorite);
      onChange?.(r.favorite);
    } finally {
      setBusy(false);
    }
  };

  return (
    <button
      type="button"
      onClick={toggle}
      disabled={on === null || busy}
      aria-pressed={!!on}
      title={tr(on ? "取消收藏" : "收藏")}
      className={`rounded-md border px-2 py-0.5 text-xs transition ${
        on ? "border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-300" : "border-line bg-card text-muted hover:text-ink"
      }`}
    >
      {tr(on ? "★ 已收藏" : "☆ 收藏")}
    </button>
  );
}
