"""右上角订阅额度：从最近一次调用的 rate_limit_event 快照计算各窗口剩余比例。
快照字段名照抄 2026-12-03 实测的 stream-json 输出；比例是结构占位，不是财务数据。"""

from datetime import UTC, datetime

from app.api.llm import subscription_status
from app.models import LLMUsageRow


def snap(util, reset_epoch):
    return {"status": "allowed", "rateLimitType": "five_hour", "resetsAt": reset_epoch,
            "overageStatus": "rejected", "overageDisabledReason": "org_level_disabled", "isUsingOverage": False,
            "unifiedWindows": {"five_hour": {"utilization": util, "resetsAt": reset_epoch, "status": "allowed"},
                               "seven_day": {"utilization": 0.25, "resetsAt": reset_epoch + 86400, "status": "allowed"}}}


def test_subscription_status_uses_latest_snapshot(db_session):
    now = datetime(2026, 12, 3, 12, tzinfo=UTC)
    reset = int(now.timestamp()) + 3600
    assert subscription_status(db_session, now) is None
    db_session.add(LLMUsageRow(task_type="t", provider="claude_code", model="m", rate_limit_info=snap(0.2, reset),
                               created_at=datetime(2026, 12, 3, 10, tzinfo=UTC)))
    db_session.add(LLMUsageRow(task_type="t", provider="claude_code", model="m", rate_limit_info=snap(0.6, reset),
                               created_at=datetime(2026, 12, 3, 11, tzinfo=UTC)))
    db_session.add(LLMUsageRow(task_type="t", provider="claude_code", model="m", cache_hit=True,
                               created_at=datetime(2026, 12, 3, 11, 30, tzinfo=UTC)))   # 没有快照的行被跳过
    db_session.flush()
    s = subscription_status(db_session, now)
    five, seven = s["windows"]
    assert five["name"] == "five_hour" and abs(five["remaining_ratio"] - 0.4) < 1e-9 and not five["expired"]
    assert seven["label"] == "7 天" and abs(seven["used_ratio"] - 0.25) < 1e-9
    assert s["overage"] == {"status": "rejected", "disabled_reason": "org_level_disabled", "in_use": False}
    later = datetime.fromtimestamp(reset + 1, UTC)
    assert subscription_status(db_session, later)["windows"][0]["expired"] is True
