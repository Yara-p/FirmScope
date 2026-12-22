"""行业基准下载与导入（Damodaran 每年 1 月；Census QFR 每季度）。

用法（在 backend/ 下）：
    .venv\\Scripts\\python -m app.pipeline.benchmarks download damodaran 2026
    .venv\\Scripts\\python -m app.pipeline.benchmarks import damodaran 2026
    .venv\\Scripts\\python -m app.pipeline.benchmarks download qfr 2026Q3
    .venv\\Scripts\\python -m app.pipeline.benchmarks import qfr 2026Q3

文件存在 data/raw/<source>/<period>/，同目录 _meta.json 记录下载地址和服务器 Last-Modified。
重新导入同一期数据会整体替换旧记录。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_sources.benchmarks import (
    StatRow,
    benchmarks_config,
    damodaran_cross_derive,
    parse_damodaran_members,
    parse_damodaran_xls,
    parse_qfr,
    qfr_stat_rows,
)
from app.models import BenchmarkDataset, IndustryMember, IndustryStat

USER_AGENT = "FirmScope personal research tool"


def raw_dir(source: str, period: str) -> Path:
    return get_settings().data_dir / "raw" / source / period


def _files(source: str) -> list[tuple[str, str]]:
    cfg = benchmarks_config()[source]
    if source == "damodaran":
        names = [cfg["members_file"], *cfg["datasets"].keys()]
        return [(n, cfg["base_url"] + n) for n in names]
    return [(cfg["file_name"], cfg["url"])]


def download(source: str, period: str, *, client: httpx.Client | None = None) -> list[Path]:
    """下载缺失的文件；已存在的不重复下载，只补记 Last-Modified。"""
    folder = raw_dir(source, period)
    folder.mkdir(parents=True, exist_ok=True)
    meta_path = folder / "_meta.json"
    meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True)
    paths = []
    try:
        for name, url in _files(source):
            path = folder / name
            if path.exists():
                resp = client.head(url)
            else:
                resp = client.get(url)
                resp.raise_for_status()
                path.write_bytes(resp.content)
            lm = resp.headers.get("last-modified")
            meta[name] = {
                "url": url,
                "last_modified": parsedate_to_datetime(lm).date().isoformat() if lm else None,
                "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            paths.append(path)
    finally:
        if own:
            client.close()
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return paths


def _meta(folder: Path) -> dict[str, Any]:
    p = folder / "_meta.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _replace_dataset(session: Session, *, source: str, file_name: str, title: str, period: str,
                     published_on: date | None, url: str) -> BenchmarkDataset:
    old = session.scalars(select(BenchmarkDataset).where(
        BenchmarkDataset.source == source, BenchmarkDataset.file_name == file_name,
        BenchmarkDataset.period == period)).first()
    if old is not None:
        session.execute(delete(IndustryStat).where(IndustryStat.dataset_id == old.id))
        session.execute(delete(IndustryMember).where(IndustryMember.dataset_id == old.id))
        session.delete(old)
        session.flush()
    ds = BenchmarkDataset(source=source, file_name=file_name, title=title, period=period,
                          published_on=published_on, url=url)
    session.add(ds)
    session.flush()
    return ds


def _add_stats(session: Session, ds: BenchmarkDataset, rows: list[StatRow]) -> None:
    seen: set[tuple[str, str, str]] = set()
    for r in rows:
        k = (r.industry, r.key, r.period)
        if k in seen:  # 同一文件里重复的行业名只取第一行
            continue
        seen.add(k)
        session.add(IndustryStat(dataset_id=ds.id, source=ds.source, industry=r.industry, stat_key=r.key,
                                 period=r.period, value=r.value, unit=r.unit, label=r.label))


def import_damodaran(session: Session, period: str, folder: Path | None = None) -> dict[str, int]:
    cfg = benchmarks_config()["damodaran"]
    folder = folder or raw_dir("damodaran", period)
    meta = _meta(folder)
    counts: dict[str, int] = {}
    parsed_all = {name: parse_damodaran_xls(folder / name, spec, period) for name, spec in cfg["datasets"].items()}
    derived = damodaran_cross_derive(parsed_all, cfg.get("cross_derive") or {}, period)
    for name, parsed in parsed_all.items():
        rows = parsed.rows + derived.get(name, [])
        ds = _replace_dataset(session, source="damodaran", file_name=name, title=parsed.title, period=period,
                              published_on=parsed.published_on, url=cfg["base_url"] + name)
        _add_stats(session, ds, rows)
        counts[name] = len(rows)
    name = cfg["members_file"]
    members = parse_damodaran_members(folder / name)
    lm = meta.get(name, {}).get("last_modified")
    ds = _replace_dataset(session, source="damodaran", file_name=name, title="Industry ↔ Company list (US)",
                          period=period, published_on=date.fromisoformat(lm) if lm else None,
                          url=cfg["base_url"] + name)
    seen: set[str] = set()
    for m in members:
        if m.exchange_ticker in seen:
            continue
        seen.add(m.exchange_ticker)
        session.add(IndustryMember(dataset_id=ds.id, company_name=m.company_name, exchange_ticker=m.exchange_ticker,
                                   ticker=m.ticker, industry=m.industry, sector=m.sector, sic=m.sic))
    counts[name] = len(seen)
    session.commit()
    return counts


def import_qfr(session: Session, period: str, folder: Path | None = None) -> dict[str, int]:
    cfg = benchmarks_config()["qfr"]
    folder = folder or raw_dir("qfr", period)
    name = cfg["file_name"]
    latest, groups = parse_qfr(folder / name, cfg)
    if latest != period:
        raise ValueError(f"{name} 的最新季度是 {latest}，与目录名 {period} 不一致")
    lm = _meta(folder).get(name, {}).get("last_modified")
    ds = _replace_dataset(session, source="qfr", file_name=name,
                          title=f"Quarterly Financial Report, {cfg['size_class']}", period=latest,
                          published_on=date.fromisoformat(lm) if lm else None, url=cfg["url"])
    rows = qfr_stat_rows(groups)
    _add_stats(session, ds, rows)
    session.commit()
    return {name: len(rows), "industries": len(groups)}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="FirmScope 行业基准下载 / 导入")
    p.add_argument("action", choices=["download", "import"])
    p.add_argument("source", choices=["damodaran", "qfr"])
    p.add_argument("period", help="damodaran 用年份（如 2026）；qfr 用季度（如 2026Q2）")
    args = p.parse_args(argv)
    if args.action == "download":
        for path in download(args.source, args.period):
            print(f"{path}  {path.stat().st_size:,} bytes")
        return 0
    from app.db import SessionLocal

    with SessionLocal() as session:
        fn = import_damodaran if args.source == "damodaran" else import_qfr
        for k, v in fn(session, args.period).items():
            print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
