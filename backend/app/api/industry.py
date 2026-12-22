"""阶段 5：搜索、收藏、行业列表、行业页。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.analysis.benchmarks import (
    company_value,
    damodaran_industry_of,
    industry_by_slug,
    industry_names,
    members_dataset_id,
    slugify,
)
from app.analysis.company_info import build_company_info
from app.analysis.industry_page import build_industry
from app.data_sources.base import DataUnavailable
from app.db import get_session
from app.models import Company, Favorite, IndustryMember

router = APIRouter(tags=["industry"])

# 主页收藏卡片上显示的核心指标
FAVORITE_METRICS = ["revenue_yoy", "operating_margin", "roic", "fcf_margin"]
SEARCH_LIMIT = 20


# ---------------------------------------------------------------- 行业


def _industry_rows(session: Session) -> list[dict[str, Any]]:
    names = industry_names(session)
    ds_id = members_dataset_id(session)
    counts: Counter[str] = Counter()
    sectors: dict[str, Counter[str]] = defaultdict(Counter)
    if ds_id is not None:
        for ind, sector, n in session.execute(select(IndustryMember.industry, IndustryMember.sector, func.count())
                                              .where(IndustryMember.dataset_id == ds_id)
                                              .group_by(IndustryMember.industry, IndustryMember.sector)):
            counts[ind] += n
            if sector:
                sectors[ind][sector] += n
    lib = _library_by_industry(session)
    favs = _fav_keys(session, "industry")
    return [{"name": n, "slug": slugify(n), "member_count": counts.get(n, 0),
             "sector": sectors[n].most_common(1)[0][0] if sectors.get(n) else None,
             "library": lib.get(n, []), "favorite": n in favs} for n in names]


def _library_by_industry(session: Session) -> dict[str, list[str]]:
    ds_id = members_dataset_id(session)
    if ds_id is None:
        return {}
    out: dict[str, list[str]] = defaultdict(list)
    for ticker, ind in session.execute(select(Company.ticker, IndustryMember.industry).join(
            IndustryMember, IndustryMember.ticker == Company.ticker).where(IndustryMember.dataset_id == ds_id)):
        if ticker not in out[ind]:
            out[ind].append(ticker)
    return out


@router.get("/industries")
def list_industries(session: Session = Depends(get_session)) -> dict:
    rows = _industry_rows(session)
    return {"industries": rows,
            "unavailable_reason": None if rows else "未导入 Damodaran 数据：在 backend/ 下运行 python -m app.pipeline.benchmarks import damodaran <年份>"}


@router.get("/industry/{slug}")
def industry_page(slug: str, highlight: str | None = None, session: Session = Depends(get_session)) -> dict:
    name = industry_by_slug(session, slug)
    if name is None:
        raise HTTPException(404, f"没有这个行业：{slug}")
    company = None
    if highlight:
        company = session.scalars(select(Company).where(func.upper(Company.ticker) == highlight.upper())).first()
    out = build_industry(session, name, company)
    out["favorite"] = name in _fav_keys(session, "industry")
    return out


@router.get("/company/{ticker}/industry")
def company_industry(ticker: str, session: Session = Depends(get_session)) -> dict:
    """公司页“行业”tab：公司在 Damodaran 名单里的行业，带本公司高亮。"""
    company = session.scalars(select(Company).where(func.upper(Company.ticker) == ticker.upper())).first()
    if company is None:
        raise HTTPException(404, f"{ticker.upper()} 尚未入库")
    member = damodaran_industry_of(session, company.ticker)
    if member is None:
        return {"unavailable_reason": f"Damodaran 行业名单里没有 {company.ticker}（或未导入 Damodaran 数据）"}
    out = build_industry(session, member.industry, company)
    out["favorite"] = member.industry in _fav_keys(session, "industry")
    return out


# ---------------------------------------------------------------- 搜索


def _ticker_table() -> tuple[list[dict[str, str]], str | None]:
    from app.data_sources.sec import SecEdgarProvider, WWW_BASE, TTL_TICKERS

    try:
        data = SecEdgarProvider().client.get_json(f"{WWW_BASE}/files/company_tickers.json",
                                                  cache_key="company_tickers.json", max_age_seconds=TTL_TICKERS)
    except (DataUnavailable, Exception) as e:  # noqa: BLE001 — 搜索降级为只查库里的公司，并说明原因
        return [], f"SEC 代码表不可用（{getattr(e, 'reason', e)}），只搜索库里已有的公司"
    return [{"ticker": r["ticker"].upper(), "name": r["title"]} for r in data.values()], None


def search_companies(session: Session, q: str, limit: int = SEARCH_LIMIT) -> tuple[list[dict[str, Any]], str | None]:
    ql = q.strip().lower()
    library = {c.ticker.upper(): c for c in session.scalars(select(Company)) if c.ticker}
    table, note = _ticker_table()
    seen: dict[str, dict[str, str]] = {}
    for c in library.values():
        seen[c.ticker.upper()] = {"ticker": c.ticker.upper(), "name": c.name}
    for r in table:
        seen.setdefault(r["ticker"], r)

    def rank(r: dict[str, str]) -> int | None:
        t, n = r["ticker"].lower(), r["name"].lower()
        if t == ql:
            return 0
        if t.startswith(ql):
            return 1
        if n.startswith(ql):
            return 2
        if ql in n:
            return 3
        return None

    hits = sorted(((rk, r) for r in seen.values() if (rk := rank(r)) is not None),
                  key=lambda x: (x[0], x[1]["ticker"] not in library, len(x[1]["ticker"]), x[1]["ticker"]))[:limit]
    favs = _fav_keys(session, "company")
    ds_id = members_dataset_id(session)
    industries: dict[str, str] = {}
    if ds_id is not None and hits:
        for t, ind in session.execute(select(IndustryMember.ticker, IndustryMember.industry).where(
                IndustryMember.dataset_id == ds_id, IndustryMember.ticker.in_([r["ticker"] for _, r in hits]))):
            industries.setdefault(t, ind)
    out = [{"ticker": r["ticker"], "name": r["name"], "in_library": r["ticker"] in library,
            "favorite": r["ticker"] in favs, "industry": industries.get(r["ticker"]),
            "industry_slug": slugify(industries[r["ticker"]]) if r["ticker"] in industries else None}
           for _, r in hits]
    return out, note


@router.get("/search")
def search(q: str = Query("", max_length=100),
           kind: Literal["all", "company", "industry", "favorite"] = "all",
           session: Session = Depends(get_session)) -> dict:
    q = q.strip()
    if not q:
        return {"companies": [], "industries": [], "note": None}
    companies: list[dict[str, Any]] = []
    industries: list[dict[str, Any]] = []
    note = None
    if kind in ("all", "company", "favorite"):
        companies, note = search_companies(session, q)
    if kind in ("all", "industry", "favorite"):
        ql = q.lower()
        industries = [r for r in _industry_rows(session) if ql in r["name"].lower() or ql in (r["sector"] or "").lower()]
    if kind == "favorite":
        companies = [c for c in companies if c["favorite"]]
        industries = [i for i in industries if i["favorite"]]
    return {"companies": companies, "industries": industries, "note": note}


# ---------------------------------------------------------------- 收藏


def _fav_keys(session: Session, kind: str) -> set[str]:
    return set(session.scalars(select(Favorite.key).where(Favorite.kind == kind)))


class FavoriteIn(BaseModel):
    kind: Literal["company", "industry"]
    key: str


def _norm_key(kind: str, key: str) -> str:
    return key.strip().upper() if kind == "company" else key.strip()


@router.post("/favorites")
def add_favorite(body: FavoriteIn, session: Session = Depends(get_session)) -> dict:
    key = _norm_key(body.kind, body.key)
    if not key:
        raise HTTPException(400, "key 不能为空")
    if body.kind == "industry" and key not in industry_names(session):
        raise HTTPException(404, f"没有这个行业：{key}")
    if session.scalars(select(Favorite).where(Favorite.kind == body.kind, Favorite.key == key)).first() is None:
        session.add(Favorite(kind=body.kind, key=key))
        session.commit()
    return {"kind": body.kind, "key": key, "favorite": True}


@router.delete("/favorites/{kind}/{key}")
def remove_favorite(kind: Literal["company", "industry"], key: str, session: Session = Depends(get_session)) -> dict:
    key = _norm_key(kind, key)
    session.execute(delete(Favorite).where(Favorite.kind == kind, Favorite.key == key))
    session.commit()
    return {"kind": kind, "key": key, "favorite": False}


def _company_card(session: Session, ticker: str) -> dict[str, Any]:
    company = session.scalars(select(Company).where(func.upper(Company.ticker) == ticker)).first()
    if company is None:
        return {"ticker": ticker, "name": None, "in_library": False, "metrics": [], "red_flags": None,
                "unavailable_reason": "尚未入库"}
    info = build_company_info(session, company)
    cards = {c["metric_id"]: c for c in info["cards"]}
    metrics = []
    for mid in FAVORITE_METRICS:
        c = cards.get(mid)
        if c is None:
            continue
        metrics.append({"metric_id": mid, "name_en": c["name_en"], "unit": c["unit"], "direction": c["direction"],
                        "value": company_value(session, company, mid),
                        "status": c["benchmark"]["status"], "status_label": c["benchmark"]["status_label"]})
    flags = Counter(f["status"] for f in info["red_flags"])
    return {
        "ticker": company.ticker, "name": company.name, "in_library": True,
        "industry": (info.get("industry") or {}).get("damodaran"),
        "industry_slug": (info.get("industry") or {}).get("damodaran_slug"),
        "unsupported": info["unsupported"], "metrics": metrics,
        "red_flags": {"alert": flags.get("alert", 0), "watch": flags.get("watch", 0),
                      "items": [{"name": f["name"], "status": f["status"], "status_label": f["status_label"]}
                                for f in info["red_flags"] if f["status"] in ("alert", "watch")]},
        "unavailable_reason": None,
    }


@router.get("/favorites")
def list_favorites(session: Session = Depends(get_session)) -> dict:
    favs = list(session.scalars(select(Favorite).order_by(Favorite.created_at.desc())))
    ind_rows = {r["name"]: r for r in _industry_rows(session)} if any(f.kind == "industry" for f in favs) else {}
    return {
        "companies": [_company_card(session, f.key) for f in favs if f.kind == "company"],
        "industries": [ind_rows.get(f.key, {"name": f.key, "slug": slugify(f.key), "member_count": 0, "sector": None,
                                            "library": [], "favorite": True,
                                            "unavailable_reason": "最新 Damodaran 数据里没有这个行业"})
                       for f in favs if f.kind == "industry"],
    }


@router.get("/favorites/{kind}/{key}")
def favorite_status(kind: Literal["company", "industry"], key: str, session: Session = Depends(get_session)) -> dict:
    key = _norm_key(kind, key)
    return {"kind": kind, "key": key, "favorite": key in _fav_keys(session, kind)}
