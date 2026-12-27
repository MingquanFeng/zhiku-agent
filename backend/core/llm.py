"""统一 LLM 网关接口与适配器（M-19/M-07）。

业务层仅依赖 LLMClient 抽象，不绑定单一模型供应商（AGENTS.md）。
"""

import json
import re
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass

from backend.core.config import Settings, get_settings

_EVIDENCE_HEADER_RE = re.compile(r"^\[(\d+)\]\s*(.+)$", re.MULTILINE)


@dataclass
class LLMResponse:
    content: str
    model: str
    provider: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0


class LLMError(RuntimeError):
    """模型调用失败。"""


class LLMClient(ABC):
    """统一对话模型接口。"""

    provider: str = "llm"

    @abstractmethod
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """执行一次对话补全。"""


class OpenAICompatibleLLMClient(LLMClient):
    """基于标准库 urllib 的 OpenAI 兼容 /chat/completions 客户端。"""

    provider = "openai"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not api_key:
            raise LLMError("llm_api_key is required for openai provider")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        t0 = time.perf_counter()
        url = f"{self.base_url}/chat/completions"
        payload = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise LLMError(f"openai HTTP {exc.code}: {detail}") from exc
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"openai request failed: {exc}") from exc

        choices = body.get("choices") or []
        if not choices:
            raise LLMError("openai response missing choices")
        content = (choices[0].get("message") or {}).get("content") or ""
        usage = body.get("usage") or {}
        return LLMResponse(
            content=content,
            model=body.get("model") or self.model,
            provider=self.provider,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )


class LocalExtractiveLLMClient(LLMClient):
    """离线确定性回答器（无云端 API Key 时用于本地闭环与自动化测试）。"""

    provider = "local"
    model = "local-extractive"

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        t0 = time.perf_counter()
        user_text = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        # 截断尾部约束指令，避免被当作最后一个证据块内容拼入回答
        evidence_text = user_text.split("\n\n请仅依据上述知识证据", 1)[0]
        blocks = re.split(r"\n(?=\[\d+\]\s)", evidence_text)
        evidences: list[tuple[str, str]] = []
        for blk in blocks:
            m = _EVIDENCE_HEADER_RE.match(blk.strip())
            if not m:
                continue
            idx = m.group(1)
            lines = [ln.strip() for ln in blk.splitlines()[1:] if ln.strip()]
            snippet = " ".join(lines)[:220]
            if snippet:
                evidences.append((idx, snippet))

        system_text = next(
            (m.get("content", "") for m in messages if m.get("role") == "system"),
            "",
        )
        is_research = "研究报告" in system_text

        if not evidences:
            answer = "当前知识库中没有检索到足以支持回答的相关资料。"
        elif is_research:
            goal_line = user_text.splitlines()[0].replace("用户问题：", "").strip()
            parts = [
                f"## 研究目标\n{goal_line}",
                "## 核心结论\n已综合知识库中检索到的多份证据片段进行归纳 [1]。",
                "## 关键证据与对比",
            ]
            for idx, snippet in evidences[:5]:
                parts.append(f"- {snippet} [{idx}]")
            parts.append("## 未覆盖问题与建议\n- 当前结论仅基于本地已索引资料，如需更全面对比可补充相关文档。")
            answer = "\n\n".join(parts)
        else:
            parts = ["根据知识库检索到的资料，要点如下："]
            for idx, snippet in evidences[:3]:
                parts.append(f"- {snippet} [{idx}]")
            answer = "\n".join(parts)

        prompt_tokens = max(1, sum(len(m.get("content", "")) for m in messages) // 4)
        completion_tokens = max(1, len(answer) // 4)
        return LLMResponse(
            content=answer,
            model=self.model,
            provider=self.provider,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    """按配置返回统一 LLMClient 实例。"""
    cfg = settings or get_settings()
    if cfg.llm_provider == "openai":
        return OpenAICompatibleLLMClient(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model=cfg.llm_model,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if cfg.llm_provider == "local":
        return LocalExtractiveLLMClient()
    raise ValueError(f"unsupported llm_provider: {cfg.llm_provider}")
