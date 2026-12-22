"""数据库模型。核心表在 core，阶段 3 的申报原文、抽取结果、用量在 research。"""

from app.models.base import Base
from app.models.chat import ChatMessageRow, ChatNote, ChatSession
from app.models.checks import SourceCheck
from app.models.credit import Bond, BondPrice, Covenant, Rating
from app.models.core import Company, Filing, LLMCache, MetricValue, XbrlFact
from app.models.industry import BenchmarkDataset, Favorite, IndustryMember, IndustryStat
from app.models.research import (
    CompanySummary,
    CompanyProfile,
    EmbeddingCache,
    ExtractionJob,
    FilingCheck,
    FilingSection,
    LLMUsageRow,
    MdnaItem,
    RiskComparison,
    RiskItem,
    Segment,
)
from app.models.settings import AppSetting
from app.models.valuation import DcfScenario, Strategy, Thesis, ThesisCheck

__all__ = [
    "AppSetting", "Base", "BenchmarkDataset", "Favorite", "IndustryMember", "IndustryStat", "ChatMessageRow", "ChatNote", "ChatSession", "Company", "CompanyProfile", "CompanySummary", "EmbeddingCache", "ExtractionJob", "Filing", "FilingCheck", "FilingSection",
    "LLMCache", "LLMUsageRow", "MdnaItem", "MetricValue", "RiskComparison", "RiskItem", "Segment", "XbrlFact",
    "DcfScenario", "Strategy", "Thesis", "ThesisCheck",
    "Bond", "BondPrice", "Covenant", "Rating", "SourceCheck",
]
