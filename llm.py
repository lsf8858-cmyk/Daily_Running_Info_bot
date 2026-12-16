# -*- coding: utf-8 -*-
"""
LLM 呼叫層：Gemini（預設，免費額度）／Groq（免費額度）／Claude（付費）。

由環境變數 LLM_PROVIDER 決定主要供應商（gemini / groq / claude），
主要供應商失敗時，會自動改用其他「有設定 API key」的供應商。

模型名稱會隨供應商更新而下架，因此：
  1. 每家都可用環境變數指定：GEMINI_MODEL、GROQ_MODEL、CLAUDE_MODEL
  2. 沒指定時，依下方清單由前往後嘗試
  3. 清單裡的模型都不能用時，自動向供應商查詢「目前可用模型清單」挑一個
     （併入舊版新聞機器人的自動選模型功能）

暫時性錯誤（429 額度／速率、500、502、503 過載、529）會等一下再重試同一模型，
等待時間逐次拉長；同一模型持續過載才換下一個模型。

註：Gemini 一律走原生端點並把金鑰放在 x-goog-api-key header。
    舊版走 OpenAI 相容端點，而新版 AQ. 開頭的金鑰在該端點可能被拒絕【推論，待實測】。
"""
import json
import os
import re
import time

import requests

TIMEOUT = 180

GEMINI_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest"]
GROQ_MODELS = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]
CLAUDE_MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5"]

# 自動挑模型時：偏好的關鍵字（依序）與要避開的關鍵字
AUTO_PICK = {
    "gemini": {"prefer": ["flash"],
               "avoid": ["lite", "image", "tts", "audio", "live", "embedding", "vision",
                         "preview", "exp", "thinking", "robotics", "computer-use", "nano", "gemma"]},
    "groq": {"prefer": ["gpt-oss-120b", "llama-3.3-70b", "70b"],
             "avoid": ["whisper", "tts", "guard", "embed", "vision", "distil", "compound"]},
}

RETRY_STATUS = (429, 500, 502, 503, 529)
WAITS = [15, 30, 60]        # 同一模型遇暫時性錯誤的等待秒數（最多重試 3 次）
WAIT_429 = 65               # 429 多半是每分鐘速率上限，等 65 秒最穩


class LLMError(Exception):
    pass


class _ModelGone(Exception):
    """模型不存在或已下架，換下一個模型。"""


class _Busy(Exception):
    """暫時性錯誤（過載、額度），可等一下再試。"""


def _models(env_name, defaults):
    custom = os.getenv(env_name, "").strip()
    return [custom] + [m for m in defaults if m != custom] if custom else list(defaults)


def _version_key(s):
    return [int(n) for n in re.findall(r"\d+", s)]


def _auto_pick(provider, ids, exclude):
    cfg = AUTO_PICK[provider]
    ok = [i for i in ids if i not in exclude and not any(a in i.lower() for a in cfg["avoid"])]
    for kw in cfg["prefer"]:
        hits = sorted((i for i in ok if kw in i.lower()), key=_version_key, reverse=True)
        if hits:
            return hits[0]
    return ok[0] if ok else None


def _run_models(provider, candidates, call_one, list_models):
    """依序嘗試模型；暫時性錯誤先重試，模型下架就換下一個，最後才自動查詢可用模型。"""
    tried, last = set(), None
    queue = list(candidates)
    discovered = False
    while True:
        if not queue:
            if discovered or list_models is None:
                break
            discovered = True
            try:
                pick = _auto_pick(provider, list_models(), tried)
            except requests.RequestException as e:
                last = f"查詢模型清單失敗：{e}"
                break
            if not pick:
                break
            print(f"[LLM] {provider} 清單模型都不能用，自動改用 {pick}", flush=True)
            queue.append(pick)
        model = queue.pop(0)
        if model in tried:
            continue
        tried.add(model)
        for attempt in range(len(WAITS) + 1):
            try:
                text = call_one(model)
                print(f"[LLM] {provider} / {model}", flush=True)
                return text
            except _ModelGone as e:
                last = f"{model}: {e}"
                print(f"[LLM] {provider} 模型 {model} 無法使用，換下一個", flush=True)
                break
            except (_Busy, requests.RequestException) as e:
                last = f"{model}: {e}"
                if attempt >= len(WAITS):
                    print(f"[LLM] {provider} 模型 {model} 持續失敗，換下一個", flush=True)
                    break
                wait = WAIT_429 if "429" in str(e) else WAITS[attempt]
                print(f"[LLM] {provider}/{model} 第 {attempt + 1} 次失敗：{str(e)[:160]}；"
                      f"{wait} 秒後重試", flush=True)
                time.sleep(wait)
    raise LLMError(f"{provider} 全部模型失敗：{last}")


def _check(r, model):
    if r.status_code in (400, 404) and "model" in r.text.lower():
        raise _ModelGone(f"{r.status_code} {r.text[:200]}")
    if r.status_code == 429 and ("perday" in r.text.lower().replace("_", "")
                                 or "per day" in r.text.lower()):
        # 今天的免費額度用完了，等幾分鐘也不會恢復 → 直接換下一個模型／供應商
        raise _ModelGone("429 今日免費額度已用完")
    if r.status_code in RETRY_STATUS:
        raise _Busy(f"HTTP {r.status_code} {r.text[:200]}")
    if r.status_code != 200:
        raise LLMError(f"{model}: HTTP {r.status_code} {r.text[:300]}")  # 金鑰錯誤等，不重試


# ─────────────────────────────────────────────
def _call_gemini(system, prompt):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise LLMError("未設定 GEMINI_API_KEY")
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}

    def one(model):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
        }
        r = requests.post(url, headers=headers, json=body, timeout=TIMEOUT)
        _check(r, model)
        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError):
            raise _Busy(f"回應格式異常 {str(data)[:200]}")
        if not text.strip():
            raise _Busy("回應是空的")
        return text

    def list_models():
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         headers=headers, params={"pageSize": 200}, timeout=30)
        r.raise_for_status()
        return [m["name"].removeprefix("models/") for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]

    return _run_models("gemini", _models("GEMINI_MODEL", GEMINI_MODELS), one, list_models)


def _call_groq(system, prompt):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise LLMError("未設定 GROQ_API_KEY")
    headers = {"Authorization": f"Bearer {key}"}

    def one(model):
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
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
        _check(r, model)
        return r.json()["choices"][0]["message"].get("content") or ""

    def list_models():
        r = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=30)
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    return _run_models("groq", _models("GROQ_MODEL", GROQ_MODELS), one, list_models)


def _call_claude(system, prompt):
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise LLMError("未設定 ANTHROPIC_API_KEY")

    def one(model):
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
        _check(r, model)
        return "".join(b.get("text", "") for b in r.json().get("content", [])
                       if b.get("type") == "text")

    return _run_models("claude", _models("CLAUDE_MODEL", CLAUDE_MODELS), one, None)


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


def as_obj(data, key):
    """AI 偶爾不照格式，直接回傳清單 [...] 而不是 {key: [...]}；統一轉成 dict。"""
    if isinstance(data, list):
        return {key: data}
    if isinstance(data, dict):
        if key not in data:  # 例如 {"news": [...]}：取第一個清單欄位
            for v in data.values():
                if isinstance(v, list):
                    return {key: v}
        return data
    return {key: []}


def ask_json(system, prompt, retries=1):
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
            except LLMError as e:
                errors.append(f"{provider}: {e}")
                print(f"[LLM] {provider} 失敗，改用下一家：{str(e)[:300]}", flush=True)
                break  # 該供應商重試、換模型都不行了，直接換下一家
            except (json.JSONDecodeError, ValueError) as e:
                errors.append(f"{provider}#{attempt + 1}: JSON 解析失敗 {e}")
                print(f"[LLM] {provider} 回傳的 JSON 無法解析，第 {attempt + 1} 次", flush=True)
                time.sleep(5)
    raise LLMError(" | ".join(errors)[:1500])
