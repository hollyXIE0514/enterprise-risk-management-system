"""DeepSeek 封装与调用台账。

chat() 是唯一的 LLM 调用入口，也是唯一的台账写入点：
真实调用（未注入 client）记录哈希台账，注入测试替身不写台账。
台账只存 prompt/output 的 sha256，不存原文。

配置解析（v3）：模型与服务地址可由 LLM_MODEL / LLM_BASE_URL
（环境变量或 .env）覆盖，默认 DeepSeek——换兼容服务不改代码。
"""
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

# 项目根 = riskcase-app/（本文件 src/lib/ 上溯两级）：.env 与台账默认路径
# 统一锚此解析，不随进程 CWD 漂移（终审 2026-12-03 修 1）
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _env_or_dotfile(name: str, default: str = "") -> str:
    """配置解析统一口径：环境变量优先，其次项目根 .env 同名键，最后默认值。"""
    value = os.environ.get(name)
    if value:
        return value
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip()
    return default


# 模型与服务可配置（v3 登记）：LLM_MODEL / LLM_BASE_URL 走环境变量或 .env，
# 都不填用 DeepSeek 默认。OpenAI 兼容协议下换 GLM/通义等只需改这两项。
MODEL = _env_or_dotfile("LLM_MODEL", "deepseek-chat")
BASE_URL = _env_or_dotfile("LLM_BASE_URL", "https://api.deepseek.com")

_client: OpenAI | None = None


def _get_api_key() -> str:
    key = _env_or_dotfile("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("DEEPSEEK_API_KEY 未设置（环境变量与 .env 均缺失）")
    return key


def _get_client() -> OpenAI:
    """惰性创建 DeepSeek 客户端（OpenAI 兼容协议）。"""
    global _client
    if _client is None:
        _client = OpenAI(api_key=_get_api_key(), base_url=BASE_URL)
    return _client


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _call_deepseek(**payload):
    return _get_client().chat.completions.create(**payload)


def chat(messages: list[dict], *, temperature: float = 0.0, client: Any = None) -> str:
    if client is None:
        start = time.perf_counter()
        completion = _call_deepseek(model=MODEL, messages=messages, temperature=temperature)
        latency_ms = int((time.perf_counter() - start) * 1000)
        # DeepSeek 偶发返回 null content：兜空串防 record_call encode 崩溃
        # （API 费已花，不能白崩；Task 1 停靠 Minor 1 的就地修复）
        content = completion.choices[0].message.content or ""
        record_call(
            node="chat",
            prompt=json.dumps(messages, ensure_ascii=False),
            output=content,
            latency_ms=latency_ms,
        )
        return content
    # 注入测试替身：只透传参数，不写台账
    completion = client.chat.completions.create(
        model=MODEL, messages=messages, temperature=temperature
    )
    return completion.choices[0].message.content


def record_call(
    node: str,
    prompt: str,
    output: str,
    latency_ms: int,
    path: str = "logs/llm_calls.jsonl",
) -> None:
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "node": node,
        "model": MODEL,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "output_sha256": hashlib.sha256(output.encode("utf-8")).hexdigest(),
        "latency_ms": latency_ms,
    }
    ledger = Path(path)
    if not ledger.is_absolute():
        ledger = PROJECT_ROOT / ledger   # 相对路径锚项目根，台账不散落任意 CWD
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
