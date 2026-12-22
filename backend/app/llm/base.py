"""LLMProvider 统一接口（SPEC 6.1 / 6.2）。

- 结构化任务一律走 complete_json：按 JSON schema 输出，解析失败抛错，不静默降级。
- 聊天走 stream_chat：逐段返回文字，最后一项是 ChatDone（用量、实际模型）；ChatControl 用于中途停止。
- system 分成“稳定部分”（知识库框架、术语，可缓存）和“本次部分”。
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class LLMRequest:
    task: str
    messages: list[ChatMessage]
    stable_system: str = ""          # 跨请求不变，放在缓存断点之前
    system: str = ""                 # 本次请求特有的说明
    model: str | None = None         # None 表示按 llm_routing.yaml
    effort: str | None = None
    max_tokens: int | None = None


@dataclass
class LLMUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class LLMJsonResult:
    data: dict[str, Any]
    model: str                       # 实际回答的模型（发生回退时可能不同于请求的模型）
    usage: LLMUsage = field(default_factory=LLMUsage)
    cost_usd: float | None = None    # 参考金额：claude_code 取 total_cost_usd（API 标价估算，不是订阅扣费）
    session_id: str | None = None
    # 订阅额度（claude_code 的 stream-json 里的 rate_limit_event；未写入官方文档，取不到时为 None）
    rate_limit: dict[str, Any] | None = None


@dataclass
class ChatDone:
    """流式聊天的最后一项。stopped = 用户中途停止（usage 可能不完整）。"""
    model: str
    usage: LLMUsage = field(default_factory=LLMUsage)
    cost_usd: float | None = None
    session_id: str | None = None
    rate_limit: dict[str, Any] | None = None
    stopped: bool = False


class ChatControl:
    """停止生成：provider 用 attach 登记终止方法（如结束子进程），cancel 可在任意线程调用。"""

    def __init__(self) -> None:
        self.cancelled = False
        self._kill: Callable[[], None] | None = None
        self._lock = threading.Lock()

    def attach(self, kill: Callable[[], None]) -> None:
        with self._lock:
            self._kill = kill
            cancelled = self.cancelled
        if cancelled:
            kill()

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True
            kill = self._kill
        if kill is not None:
            kill()


class LLMError(Exception):
    pass


class LLMRefusal(LLMError):
    def __init__(self, category: str | None, explanation: str | None):
        super().__init__(f"模型拒绝回答（{category or '未分类'}）：{explanation or ''}")
        self.category = category
        self.explanation = explanation


class LLMTruncated(LLMError):
    """输出超过 max_tokens 被截断。"""


class LLMParseError(LLMError):
    """结构化输出无法解析为 JSON。"""


class LLMRateLimited(LLMError):
    """订阅额度用尽 / 限流。批处理遇到后立即暂停整个队列（SPEC 6.1）。"""

    def __init__(self, message: str, resets_at_text: str | None = None, resets_at: object | None = None):
        super().__init__(message)
        self.resets_at_text = resets_at_text   # 原文中的恢复时间，如 "3:45pm"
        self.resets_at = resets_at             # 能解析时为 datetime（UTC）


class LLMNotConfigured(LLMError):
    """缺少 API key 或本地模型未启动。"""


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def complete_json(self, request: LLMRequest, schema: dict[str, Any], *, model: str, effort: str | None,
                      max_tokens: int) -> LLMJsonResult: ...

    @abstractmethod
    def stream_chat(self, request: LLMRequest, *, model: str, effort: str | None,
                    max_tokens: int, control: ChatControl | None = None) -> Iterator[str | ChatDone]: ...
