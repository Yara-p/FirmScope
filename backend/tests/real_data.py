"""测试用真实数据：SEC companyfacts 的子集（scripts/make_fixture.py 生成，未做修改）。"""

import json
from functools import lru_cache
from pathlib import Path

from app.data_sources.base import Fact
from app.data_sources.sec import parse_company_facts

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@lru_cache
def facts(ticker: str) -> tuple[Fact, ...]:
    data = json.loads((FIXTURES / f"{ticker.lower()}_companyfacts_subset.json").read_text(encoding="utf-8"))
    return tuple(parse_company_facts(data))
