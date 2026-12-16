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

GEMINI_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest"]
GROQ_MODELS = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]
CLAUDE_MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5"]


class LLMError(Exception):
    pass


def _models(env_name, defaults):
    custom = os.getenv(env_name, "").strip()
    return [custom] + defaults if custom else list(defaults)


# ─────────────────────────────────────────────
def _call_gemini(system, prompt):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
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
