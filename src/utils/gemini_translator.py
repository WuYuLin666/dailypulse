"""
LLM Translator - 使用 OpenAI-compatible API 翻译文本为中文
支持主模型 + 多 provider fallback（OpenAI/NVIDIA/OpenRouter/自定义）
"""

from __future__ import annotations

import base64
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import quote_plus

import httpx

logger = logging.getLogger(__name__)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

try:
    from config import (
        GEMINI_MAX_RETRIES,
        GEMINI_TIMEOUT,
        LLM_API_KEY,
        LLM_BASE_URL,
        LLM_FALLBACK_API_KEY,
        LLM_FALLBACK_BASE_URL,
        LLM_FALLBACK_MODEL,
        LLM_SUMMARY_MODEL,
        LLM_TRANSLATE,
        LLM_TRANSLATE_MODEL,
        NVIDIA_API_KEY,
        NVIDIA_BASE_URL,
        NVIDIA_FALLBACK_ENABLED,
        NVIDIA_MODEL,
        OPENROUTER_API_KEY,
        OPENROUTER_BASE_URL,
        OPENROUTER_FALLBACK_ENABLED,
        OPENROUTER_MODEL,
        OPENROUTER_SUMMARY_MODEL,
        OPENROUTER_TRANSLATE_MODEL,
        OPENAI_API_KEY,
        OPENAI_BASE_URL,
        OPENAI_FALLBACK_ENABLED,
        OPENAI_FALLBACK_MODEL,
        TRANSLATION_MAX_WORKERS,
    )
except ImportError:
    from src.config import (
        GEMINI_MAX_RETRIES,
        GEMINI_TIMEOUT,
        LLM_API_KEY,
        LLM_BASE_URL,
        LLM_FALLBACK_API_KEY,
        LLM_FALLBACK_BASE_URL,
        LLM_FALLBACK_MODEL,
        LLM_SUMMARY_MODEL,
        LLM_TRANSLATE,
        LLM_TRANSLATE_MODEL,
        NVIDIA_API_KEY,
        NVIDIA_BASE_URL,
        NVIDIA_FALLBACK_ENABLED,
        NVIDIA_MODEL,
        OPENROUTER_API_KEY,
        OPENROUTER_BASE_URL,
        OPENROUTER_FALLBACK_ENABLED,
        OPENROUTER_MODEL,
        OPENROUTER_SUMMARY_MODEL,
        OPENROUTER_TRANSLATE_MODEL,
        OPENAI_API_KEY,
        OPENAI_BASE_URL,
        OPENAI_FALLBACK_ENABLED,
        OPENAI_FALLBACK_MODEL,
        TRANSLATION_MAX_WORKERS,
    )

# Backwards-compat alias for any external callers
GEMINI_API_KEY = LLM_API_KEY


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    api_key: str
    model: str


def _build_chat_url(base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    if not base:
        return ""
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1") or base.endswith("/openai") or base.endswith("/openai/v1"):
        return f"{base}/chat/completions"
    return f"{base}/v1/chat/completions"


def _provider_chain(primary_model: Optional[str]) -> List[Provider]:
    providers: List[Provider] = []
    seen = set()

    def _select_openrouter_model(model_name: Optional[str]) -> str:
        if model_name and model_name == LLM_SUMMARY_MODEL:
            return OPENROUTER_SUMMARY_MODEL or OPENROUTER_MODEL
        return OPENROUTER_TRANSLATE_MODEL or OPENROUTER_MODEL

    def _push(name: str, base_url: str, api_key: str, model_name: str) -> None:
        chat_url = _build_chat_url(base_url)
        if not chat_url or not api_key or not model_name:
            return
        dedup_key = (chat_url, model_name, api_key)
        if dedup_key in seen:
            return
        seen.add(dedup_key)
        providers.append(Provider(name=name, base_url=chat_url, api_key=api_key, model=model_name))

    _push("primary", LLM_BASE_URL, LLM_API_KEY, primary_model or LLM_TRANSLATE_MODEL)

    if OPENROUTER_FALLBACK_ENABLED:
        _push(
            "openrouter-fallback",
            OPENROUTER_BASE_URL,
            OPENROUTER_API_KEY,
            _select_openrouter_model(primary_model),
        )

    if OPENAI_FALLBACK_ENABLED:
        _push("openai-fallback", OPENAI_BASE_URL, OPENAI_API_KEY, OPENAI_FALLBACK_MODEL)

    if NVIDIA_FALLBACK_ENABLED:
        _push("nvidia-fallback", NVIDIA_BASE_URL, NVIDIA_API_KEY, NVIDIA_MODEL)

    _push("custom-fallback", LLM_FALLBACK_BASE_URL, LLM_FALLBACK_API_KEY, LLM_FALLBACK_MODEL)

    return providers


def _call_provider(provider: Provider, prompt: str, max_tokens: int) -> str:
    headers = {
        "Authorization": f"Bearer {provider.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": provider.model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": max_tokens,
        "frequency_penalty": 0.5,
    }

    response = httpx.post(
        provider.base_url,
        json=payload,
        headers=headers,
        timeout=GEMINI_TIMEOUT,
    )
    if response.status_code == 429:
        # 免费额度限流：优先按 Retry-After 等待，避免快速重试把额度打空
        try:
            wait_s = float(response.headers.get("Retry-After") or 12)
        except ValueError:
            wait_s = 12.0
        time.sleep(max(2.0, min(wait_s, 45.0)))
    response.raise_for_status()
    data = response.json()
    return (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()


def _chat(prompt: str, max_tokens: int = 1024, model: str = None) -> str:
    """Call OpenAI-compatible chat endpoint with provider fallback chain."""
    providers = _provider_chain(primary_model=model)
    if not providers:
        return ""

    retries = max(1, int(GEMINI_MAX_RETRIES))
    for idx, provider in enumerate(providers):
        for attempt in range(retries):
            try:
                result = _call_provider(provider, prompt, max_tokens=max_tokens)
                if result:
                    return result
                logger.warning(
                    "LLM returned empty content provider=%s attempt=%s/%s",
                    provider.name,
                    attempt + 1,
                    retries,
                )
            except (httpx.HTTPError, httpx.TimeoutException, KeyError, IndexError) as e:
                logger.warning(
                    "LLM call failed provider=%s attempt=%s/%s error=%s",
                    provider.name,
                    attempt + 1,
                    retries,
                    e,
                )

            if attempt < retries - 1:
                time.sleep(min(4 * (2 ** attempt), 24))

        if idx < len(providers) - 1:
            logger.warning("Switching LLM fallback: %s -> %s", provider.name, providers[idx + 1].name)

    return ""


def translate_to_chinese(text: str, max_chars: int = 100) -> str:
    if not LLM_TRANSLATE:
        return text[:max_chars] + "..." if len(text) > max_chars else text

    if not text or len(text) < 10:
        return text

    prompt = f"""请将以下新闻标题或摘要翻译成简体中文，要求：
1. 保持原意，用词准确
2. 只输出翻译结果，不要添加任何解释

原文：
{text}"""

    result = _chat(prompt, max_tokens=1024) if LLM_API_KEY else ""
    if not result:
        # 没配 LLM Key 或调用失败时，回退到免费的 Google 翻译接口（无需 Key）
        result = _google_translate_batch([text])[0]
    if result:
        return result
    return text[:max_chars] + "..." if len(text) > max_chars else text


# --- 免费 Google 翻译回退（无需 API Key） ---
GOOGLE_T_BATCH_URL = "https://clients5.google.com/translate_a/t"
GOOGLE_T_SINGLE_URL = "https://translate.googleapis.com/translate_a/single"
_GOOGLE_HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}


def _google_translate_single(text: str) -> str:
    try:
        r = httpx.get(
            GOOGLE_T_SINGLE_URL,
            params={"client": "gtx", "sl": "auto", "tl": "zh-CN", "dt": "t", "q": text},
            headers=_GOOGLE_HEADERS,
            timeout=20,
        )
        r.raise_for_status()
        data = r.json()
        return "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
    except Exception as e:
        logger.warning("Google single translate failed: %s", e)
        return ""


def _google_translate_batch(texts: List[str]) -> List[str]:
    """批量调用 Google 免费翻译接口，按输入顺序返回译文；失败的条目回退单条接口。"""
    out: List[str] = [""] * len(texts)
    groups: List[List[tuple]] = []
    cur: List[tuple] = []
    cur_len = 0
    for idx, text in enumerate(texts):
        q = (text or "").strip()[:1500]
        if not q:
            continue
        enc_len = len(quote_plus(q))
        if cur and (cur_len + enc_len > 3600 or len(cur) >= 20):
            groups.append(cur)
            cur, cur_len = [], 0
        cur.append((idx, q))
        cur_len += enc_len + 12
    if cur:
        groups.append(cur)

    for group in groups:
        ok = False
        for attempt in range(3):
            try:
                params = [("client", "dict-chrome-ex"), ("sl", "auto"), ("tl", "zh-CN")]
                params += [("q", q) for _, q in group]
                r = httpx.get(GOOGLE_T_BATCH_URL, params=params, headers=_GOOGLE_HEADERS, timeout=30)
                r.raise_for_status()
                data = r.json()
                if isinstance(data, list) and len(data) == len(group):
                    for (idx, _), item in zip(group, data):
                        if isinstance(item, list) and item:
                            out[idx] = str(item[0]).strip()
                        elif isinstance(item, str):
                            out[idx] = item.strip()
                    ok = True
                    break
            except Exception as e:
                logger.warning("Google batch translate failed (attempt %s): %s", attempt + 1, e)
            time.sleep(2 * (attempt + 1))
        if not ok:
            for idx, q in group:
                out[idx] = _google_translate_single(q)
    return out


def translate_many(texts: List[str]) -> List[str]:
    """批量翻译：配置了 LLM Key 时并发调用 LLM，否则走免费 Google 批量翻译。"""
    items = [(t or "").strip() for t in texts]
    if not LLM_TRANSLATE:
        return items
    if not items:
        return []
    if LLM_API_KEY:
        results = list(items)
        with ThreadPoolExecutor(max_workers=TRANSLATION_MAX_WORKERS) as ex:
            futures = {ex.submit(translate_to_chinese, t, 500): i for i, t in enumerate(items) if t}
            for fut in as_completed(futures):
                i = futures[fut]
                try:
                    results[i] = fut.result() or items[i]
                except Exception:
                    results[i] = items[i]
        return results
    translated = _google_translate_batch(items)
    return [tr if tr else orig for tr, orig in zip(translated, items)]


def translate_summary_pair(summary: str) -> tuple[str, str]:
    if not summary:
        return ("", "")
    brief_cn = translate_to_chinese(summary[:200], max_chars=80)
    detail_cn = translate_to_chinese(summary, max_chars=500)
    return (brief_cn, detail_cn)


def summarize_blog_article(content: str, mode: str = "brief") -> str:
    if not content or len(content) < 50:
        return ""

    if mode == "brief":
        prompt = f"""请阅读以下文章，用一句话中文概括核心观点（最多100字）。
要求：直接说重点，忽略作者信息、日期、URL等元数据。

文章内容：
{content[:2000]}"""
        max_tokens = 256
    else:
        prompt = f"""请作为分析师，阅读以下文章并生成中文深度分析报告。
要求：
1. 忽略作者信息、URL、图片链接等元数据
2. 提取核心观点
3. 用3-4个段落组织：背景、关键发现、细节、实用价值
4. 总长度控制在300-500字

文章内容：
{content[:6000]}"""
        max_tokens = 1024

    return _chat(prompt, max_tokens=max_tokens)


def summarize_section(titles_and_summaries: list[str], section_name: str) -> str:
    """用主模型生成板块总结，输入为该板块所有文章的标题+摘要列表。"""
    if not titles_and_summaries:
        return ""
    content = "\n".join(f"- {t}" for t in titles_and_summaries)
    prompt = f"""以下是今日{section_name}板块的新闻标题与摘要：

{content}

请作为新闻编辑，用2-3句话（不超过300字）客观概括今日该板块的整体动态与主要议题，语言简洁中立，直接输出内容，不要加标题或前缀，不要重复词语。"""
    return _chat(prompt, max_tokens=512, model=LLM_SUMMARY_MODEL)


__all__ = [
    "translate_to_chinese",
    "translate_many",
    "translate_summary_pair",
    "summarize_blog_article",
    "summarize_section",
    "TRANSLATION_MAX_WORKERS",
]
