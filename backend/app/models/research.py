"""阶段 3：申报原文切分、LLM 抽取结果、用量记录（SPEC 6.2、6.5、8.3、第 11 节）。

原文只在后端保存（filing_sections），前端只拿结构化结果和出处（accession、Item、段落号）。
每条 LLM 结果都带 citations：[{accession, item_key, item_label, paragraph, quote}]，quote 由程序从本地原文取，
不是 LLM 写的。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class FilingSection(Base):
    """申报的一个 Item，按段落切分（段落号从 1 开始，是引用里的“段落位置”）。"""

    __tablename__ = "filing_sections"
    __table_args__ = (UniqueConstraint("filing_id", "item_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), index=True)
    item_key: Mapped[str] = mapped_column(String(32), comment="part_i_item_1a 等（edgartools 的分节名）")
    part: Mapped[str | None] = mapped_column(String(4))
    item: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(Text)
    paragraphs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, comment="[{n, text, bold}]")
    text_hash: Mapped[str] = mapped_column(String(64))
    parser: Mapped[str] = mapped_column(String(64), comment="切分工具及版本")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FilingCheck(Base):
    """每份 10-K 的确定性文本检查：审计师（封面 XBRL dei）、Item 9、going concern 关键词。不用 LLM。"""

    __tablename__ = "filing_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), unique=True)
    auditor_name: Mapped[str | None] = mapped_column(String(255))
    auditor_firm_id: Mapped[str | None] = mapped_column(String(16))
    auditor_location: Mapped[str | None] = mapped_column(String(255))
    item9: Mapped[dict[str, Any] | None] = mapped_column(JSON, comment="Item 9 段落及是否为 None / 不适用")
    going_concern: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, comment="命中段落（Item、段落号）")
    auditor_8k: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, comment="该 10-K 之前 N 年内含 Item 4.01（更换审计师）的 8-K，来自 SEC submissions")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExtractionJob(Base):
    """批量抽取队列：一份申报的一个任务一行。done 的不再重复处理；限流时停在 pending，恢复后从断点继续。"""

    __tablename__ = "extraction_jobs"
    __table_args__ = (UniqueConstraint("company_id", "filing_id", "task"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"))
    task: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending", comment="pending / done / failed / skipped")
    llm_calls: Mapped[int] = mapped_column(Integer, default=0, comment="实际调用 LLM 次数（不含命中缓存）")
    prompt_version: Mapped[str | None] = mapped_column(String(32), comment="完成时的 prompt 版本；版本变了要重做")
    error: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text, comment="skipped 的原因等")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class LLMUsageRow(Base):
    """每次 LLM 调用一行，包括命中 llm_cache 的（SPEC 6.5）。"""

    __tablename__ = "llm_usage"
    __table_args__ = (Index("ix_llm_usage_created", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    task_type: Mapped[str] = mapped_column(String(64))
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))
    ticker: Mapped[str | None] = mapped_column(String(16))
    accession_number: Mapped[str | None] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(16), comment="claude_code / claude_api / ollama")
    model: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, comment="参考金额（API 标价估算，不是订阅实际扣费）")
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, comment="命中本地 llm_cache，没有真正调用")
    rate_limited: Mapped[bool] = mapped_column(Boolean, default=False)
    resets_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment="限流恢复时间（能解析时）")
    resets_at_text: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)
    session_id: Mapped[str | None] = mapped_column(String(64))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    rate_limit_info: Mapped[dict | None] = mapped_column(
        JSON, comment="调用时 Claude 订阅额度快照（stream-json rate_limit_event，未写入官方文档）")


class CompanyProfile(Base):
    """公司画像（10-K Item 1）。"""

    __tablename__ = "company_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), unique=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, comment="LLM 输出，引用已解析为 citations")
    llm_cache_id: Mapped[int | None] = mapped_column(ForeignKey("llm_cache.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Segment(Base):
    """业务板块：数字来自该申报的 XBRL 实例（分部 / 产品维度）；文字说明来自 LLM。"""

    __tablename__ = "segments"
    __table_args__ = (UniqueConstraint("filing_id", "axis", "member"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"))
    axis: Mapped[str] = mapped_column(String(128), comment="XBRL 维度，如 us-gaap:StatementBusinessSegmentsAxis")
    role: Mapped[str] = mapped_column(String(16), comment="primary（卡片）/ product / geography（构成条）")
    member: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255), comment="XBRL 标签名（英文）")
    seq: Mapped[int] = mapped_column(Integer, default=0)
    values: Mapped[dict[str, Any]] = mapped_column(
        JSON, comment="{revenue: {fy: {value, period, concept, context}}, operating_income: {...}}")
    source: Mapped[str] = mapped_column(String(16), default="sec_xbrl", comment="sec_xbrl / llm（待核对）")
    description: Mapped[dict[str, Any] | None] = mapped_column(JSON, comment="LLM：说明、主要产品、citations")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RiskItem(Base):
    """风险因素条目（10-K Item 1A / 10-Q Part II Item 1A），含与上一份申报的对比状态。"""

    __tablename__ = "risk_items"
    __table_args__ = (UniqueConstraint("filing_id", "seq"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), index=True)
    item_key: Mapped[str] = mapped_column(String(32))
    seq: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(Text, comment="原文标题句（英文）")
    category: Mapped[str | None] = mapped_column(String(255), comment="申报里的分组标题")
    para_start: Mapped[int] = mapped_column(Integer)
    para_end: Mapped[int] = mapped_column(Integer)
    text_hash: Mapped[str] = mapped_column(String(64))
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, comment="LLM：一句话中文概要、分类、citations")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RiskComparison(Base):
    """两份申报风险条目的对比结果：new / intensified / softened / modified / continued / removed。"""

    __tablename__ = "risk_comparisons"
    __table_args__ = (UniqueConstraint("filing_id", "prior_filing_id", "risk_item_id", "prior_risk_item_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"))
    prior_filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"))
    risk_item_id: Mapped[int | None] = mapped_column(ForeignKey("risk_items.id"))
    prior_risk_item_id: Mapped[int | None] = mapped_column(ForeignKey("risk_items.id"))
    status: Mapped[str] = mapped_column(String(16))
    heading_similarity: Mapped[float | None] = mapped_column(Float)
    text_similarity: Mapped[float | None] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(16), comment="rule（文本相似度）/ embedding（语义配对）/ llm（措辞判断）")
    semantic_similarity: Mapped[float | None] = mapped_column(Float, comment="语义配对时的 embedding 余弦相似度")
    change: Mapped[dict[str, Any] | None] = mapped_column(JSON, comment="LLM：变化说明、citations（新旧两边）")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MdnaItem(Base):
    """MD&A 中的战略要点：priority（管理层优先事项）/ outlook（展望、指引）。"""

    __tablename__ = "mdna_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    seq: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, comment="文字、可对应的指标、方向、citations")
    llm_cache_id: Mapped[int | None] = mapped_column(ForeignKey("llm_cache.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EmbeddingCache(Base):
    """本地 embedding 结果缓存（Ollama），按（模型、文本哈希）去重：同一段文本只算一次。"""

    __tablename__ = "embedding_cache"
    __table_args__ = (UniqueConstraint("model", "text_hash"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(String(64))
    text_hash: Mapped[str] = mapped_column(String(64), comment="sha256（任务前缀 + 文本）")
    vector: Mapped[list[float]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CompanySummary(Base):
    """财务小结（kind = financial）与综合总结（kind = overall），每份 10-K 各一条（用户 2026-12-04）。
    文字由 LLM 写；数字只以占位符 {metric_id} / {metric_id:yoy} / {metric_id:FY2025} 出现，显示时从 metric_values 填入。"""

    __tablename__ = "company_summaries"
    __table_args__ = (UniqueConstraint("filing_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16), comment="financial | overall")
    data: Mapped[dict[str, Any]] = mapped_column(JSON, comment="LLM 输出；refs 已解析为指标 / 出处")
    llm_cache_id: Mapped[int | None] = mapped_column(ForeignKey("llm_cache.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
