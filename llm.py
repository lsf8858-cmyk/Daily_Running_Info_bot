"""
LLM 供應商切換層。

環境變數：
  LLM_PROVIDER   gemini（預設）｜groq｜claude
  LLM_MODEL      選填；不填就用各家預設，預設模型不存在時會自動從模型清單挑一個可用的
  GEMINI_API_KEY / GROQ_API_KEY / ANTHROPIC_API_KEY  依所選供應商設定其一

各家免費額度、模型名稱變動頻繁：某家失效時，只要改 LLM_PROVIDER 即可換家，不用改程式。
"""

from __future__ import annotations

import os
import re
import time

import requests

# 每家設定：批次大小與批次間暫停秒數，用來配合免費額度的每分鐘 token 上限
PROVIDERS = {
    "gemini": dict(
        url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        models_url="https://generativelanguage.googleapis.com/v1beta/openai/models",
        key_env="GEMINI_API_KEY",
        default_model="gemini-3.8-flash",
        prefer=["flash"],
        avoid=["lite", "image", "tts", "audio", "live", "embedding", "preview"],
        stage1_batch=90, stage2_batch=14, pause=5, article_chars=3500,
    ),
    "groq": dict(
        url="https://api.groq.com/openai/v1/chat/completions",
        models_url="https://api.groq.com/openai/v1/models",
        key_env="GROQ_API_KEY",
        default_model="openai/gpt-oss-120b",
        prefer=["gpt-oss-120b", "70b", "qwen", "llama"],
        avoid=["whisper", "guard", "tts", "embed", "8b", "compound"],
        # Groq 免費層每分鐘 token 上限低，切小批、批次間等 65 秒
        stage1_batch=30, stage2_batch=3, pause=65, article_chars=2000,
    ),
    "claude": dict(
        key_env="ANTHROPIC_API_KEY",
        default_model="claude-sonnet-5-5",
        stage1_batch=90, stage2_batch=14, pause=0, article_chars=3500,
    ),
}

_resolved_model: str | None = None
_tried_models: set[str] = set()


def provider_name() -> str:
    p = (os.environ.get("LLM_PROVIDER") or "gemini").strip().lower()
    if p not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER 只能是 {list(PROVIDERS)}，目前是 {p!r}")
    return p


def settings() -> dict:
    return PROVIDERS[provider_name()]


def _api_key() -> str:
    env = settings()["key_env"]
    key = os.environ.get(env, "").strip()
    if not key:
        raise RuntimeError(f"LLM_PROVIDER={provider_name()} 需要設定 {env}")
    return key


def _pick_model_from_list(exclude: set[str] | None = None) -> str:
    """從供應商的模型清單挑一個合適的（可排除已失敗或塞車的模型）。"""
    cfg = settings()
    exclude = exclude or set()
    r = requests.get(cfg["models_url"], headers={"Authorization": f"Bearer {_api_key()}"},
                     timeout=30)
    r.raise_for_status()
    ids = [m["id"].removeprefix("models/") for m in r.json().get("data", [])]
    ok = [i for i in ids
          if i not in exclude and not any(a in i.lower() for a in cfg["avoid"])]
    for kw in cfg["prefer"]:
        hits = [i for i in ok if kw in i.lower()]
        if hits:
            # 版本號大的排前面（例如 gemini-3.8 > gemini-3.6）
            hits.sort(key=lambda s: [int(n) if n.isdigit() else 0
                                     for n in re.findall(r"\d+", s)], reverse=True)
            return hits[0]
    if ok:
        return ok[0]
    raise RuntimeError(f"找不到可用模型，清單：{ids[:20]}")


def model_name() -> str:
    global _resolved_model
    if _resolved_model:
        return _resolved_model
    return (os.environ.get("LLM_MODEL") or "").strip() or settings()["default_model"]


def _openai_compatible(system: str, user: str, max_tokens: int) -> str:
    global _resolved_model
    cfg = settings()
    current_model = model_name()
    body = {
        "model": current_model,
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
    }
    if provider_name() == "gemini":
        body["reasoning_effort"] = "low"   # 降低思考 token，省額度
    r = requests.post(cfg["url"], json=body, timeout=240,
                      headers={"Authorization": f"Bearer {_api_key()}",
                               "Content-Type": "application/json"})
    if r.status_code in (400, 404) and "model" in r.text.lower():
        _tried_models.add(current_model)
        _resolved_model = _pick_model_from_list(exclude=_tried_models)
        print(f"  模型 {current_model} 無法使用，自動改用 {_resolved_model}", flush=True)
        return _openai_compatible(system, user, max_tokens)
    if r.status_code in (429, 500, 502, 503, 529):
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    r.raise_for_status()
    msg = r.json()["choices"][0]["message"]
    return msg.get("content") or ""


def _claude(system: str, user: str, max_tokens: int) -> str:
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": _api_key(), "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model_name(), "max_tokens": max_tokens, "system": system,
              "messages": [{"role": "user", "content": user}]},
        timeout=240,
    )
    if r.status_code in (429, 500, 502, 503, 529):
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"] if b["type"] == "text")


def call_llm(system: str, user: str, max_tokens: int = 8000) -> str:
    global _resolved_model
    fn = _claude if provider_name() == "claude" else _openai_compatible
    waits = [15, 30, 60, 90]  # 最多嘗試 5 次，遇 503 逐步拉長等待時間
    last = None
    for attempt in range(len(waits) + 1):
        try:
            return fn(system, user, max_tokens)
        except Exception as e:
            last = e
            if attempt >= len(waits):
                break
            err_str = str(e)
            # 若連續 2 次遇 503/529，嘗試切換到同供應商的下一個可用模型
            if attempt == 1 and ("503" in err_str or "529" in err_str) and "models_url" in settings():
                try:
                    cur = model_name()
                    _tried_models.add(cur)
                    _resolved_model = _pick_model_from_list(exclude=_tried_models)
                    print(f"  模型 {cur} 持續過載，改用備用模型 {_resolved_model}", flush=True)
                except Exception:
                    pass
            wait = 65 if "429" in err_str else waits[attempt]
            print(f"  {provider_name()} 第 {attempt + 1} 次失敗：{err_str[:200]}；{wait} 秒後重試",
                  flush=True)
            time.sleep(wait)
    raise RuntimeError(f"{provider_name()} API 失敗：{last}")
