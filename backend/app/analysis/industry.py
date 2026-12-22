"""“暂不支持的行业”判断（SPEC 7.2），区间配置在 config/thresholds.yaml。"""

from __future__ import annotations

from app.config import load_yaml_config


def unsupported_industry(sic: str | None) -> str | None:
    """返回行业名称（如“银行”）表示暂不支持；None 表示支持或无法判断。"""
    if not sic or not sic.isdigit():
        return None
    code = int(sic)
    for spec in load_yaml_config("thresholds").get("unsupported_industries", {}).values():
        for lo, hi in spec["sic_ranges"]:
            if lo <= code <= hi:
                return spec["label"]
    return None


def unsupported_reason(sic: str | None) -> str | None:
    label = unsupported_industry(sic)
    if label is None:
        return None
    return f"{label}业不适用通用指标体系（SIC {sic}），暂不支持该行业的专属分析"
