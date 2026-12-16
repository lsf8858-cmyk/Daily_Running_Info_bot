# -*- coding: utf-8 -*-
"""
LLM 呼叫層：Gemini（預設，免費額度）／Groq（免費額度）／Claude（付費）。

由環境變數 LLM_PROVIDER 決定主要供應商（gemini / groq / claude），
主要供應商失敗時，會自動改用其他「有設定 API key」的供應商。

模型名稱會隨供應商更新而下架，因此每家都可用環境變數覆寫：
  GEMINI_MODEL、GROQ_MODEL、CLAUDE_MODEL
沒有設定時，依下方清單由前往後嘗試。
"""
import json
import os
import re
import time

import requests

TIMEOUT = 90

<<<<<<< HEAD
GEMINI_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest"]
GROQ_MODELS = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]
CLAUDE_MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5"]
=======
_resolved_model: str | None = None
_tried_models: set[str] = set()
>>>>>>> 201027be98b784d4b8f3ec034776bae38f36535d


class LLMError(Exception):
    pass


def _models(env_name, defaults):
    custom = os.getenv(env_name, "").strip()
    return [custom] + defaults if custom else list(defaults)


# ─────────────────────────────────────────────
def _call_gemini(system, prompt):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
<<<<<<< HEAD
        raise LLMError("未設定 GEMINI_API_KEY")
    last = None
    for model in _models("GEMINI_MODEL", GEMINI_MODELS):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
        }
        # 金鑰放在 header（Google 文件建議作法；新版 AQ. 格式金鑰也適用【待實測】）
        r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=TIMEOUT)
        if r.status_code in (404, 400) and "model" in r.text.lower():
            last = f"{model}: {r.status_code} {r.text[:200]}"
            continue  # 模型不存在或已下架 → 換下一個
        if r.status_code == 429:
            last = f"{model}: 429 額度用完"
            continue
        if r.status_code != 200:
            last = f"{model}: {r.status_code} {r.text[:300]}"
            continue
        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError):
            last = f"{model}: 回應格式異常 {str(data)[:300]}"
            continue
        print(f"[LLM] gemini / {model}")
        return text
    raise LLMError(f"Gemini 全部模型失敗：{last}")


def _call_groq(system, prompt):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise LLMError("未設定 GROQ_API_KEY")
    last = None
    for model in _models("GROQ_MODEL", GROQ_MODELS):
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "temperature": 0.3,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=TIMEOUT,
        )
        if r.status_code != 200:
            last = f"{model}: {r.status_code} {r.text[:300]}"
            continue
        print(f"[LLM] groq / {model}")
        return r.json()["choices"][0]["message"]["content"]
    raise LLMError(f"Groq 全部模型失敗：{last}")


def _call_claude(system, prompt):
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise LLMError("未設定 ANTHROPIC_API_KEY")
    last = None
    for model in _models("CLAUDE_MODEL", CLAUDE_MODELS):
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 4000,
                "temperature": 0.3,
                "system": system + "\n只輸出 JSON，不要加任何說明文字或 ``` 標記。",
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=TIMEOUT,
        )
        if r.status_code != 200:
            last = f"{model}: {r.status_code} {r.text[:300]}"
            continue
        print(f"[LLM] claude / {model}")
        return "".join(b.get("text", "") for b in r.json().get("content", []))
    raise LLMError(f"Claude 全部模型失敗：{last}")


PROVIDERS = {"gemini": _call_gemini, "groq": _call_groq, "claude": _call_claude}
KEY_ENV = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "claude": "ANTHROPIC_API_KEY"}


def _parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def ask_json(system, prompt, retries=2):
    """呼叫 LLM 並回傳 dict。主要供應商失敗會自動換備援供應商。"""
    primary = os.getenv("LLM_PROVIDER", "gemini").strip().lower() or "gemini"
    order = [primary] + [p for p in PROVIDERS if p != primary]
    order = [p for p in order if p in PROVIDERS and os.getenv(KEY_ENV[p], "").strip()]
    if not order:
        raise LLMError("沒有任何 LLM API key（GEMINI_API_KEY / GROQ_API_KEY / ANTHROPIC_API_KEY）")

    errors = []
    for provider in order:
        for attempt in range(retries + 1):
            try:
                return _parse_json(PROVIDERS[provider](system, prompt))
            except (LLMError, requests.RequestException, json.JSONDecodeError, ValueError) as e:
                errors.append(f"{provider}#{attempt + 1}: {e}")
                print(f"[LLM] {provider} 第 {attempt + 1} 次失敗：{str(e)[:200]}")
                if isinstance(e, LLMError):
                    break  # 該供應商所有模型都不行，直接換下一家
                time.sleep(5)
    raise LLMError(" | ".join(errors)[:1500])
=======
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
>>>>>>> 201027be98b784d4b8f3ec034776bae38f36535d
