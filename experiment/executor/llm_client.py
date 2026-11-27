# experiment/executor/llm_client.py
"""
LLM adapter layer for the E1 Executor. Deliberately NOT the 'openai' SDK —
in this environment its HTTP client fails to decompress real API responses
(a local httpx2-fork bug, confirmed via a raw curl succeeding against the
same endpoint/key); a plain httpx call, the same convention every other
I/O-boundary service in this project already uses
(TerminologyService/InstanceValidationService), sidesteps it entirely and
is one dependency lighter besides.

Four implementations, all satisfying the same LLMClient protocol, so
run_case.py never knows which one it's talking to:
  - OpenAIHttpLLMClient — real calls, explicit retry/timeout (registered in
    ExecutionConfig, never implicit), JSON-mode structured output.
  - GeminiHttpLLMClient — same contract, Google's Generative Language API
    (API-key-via-query-param, generateContent, responseMimeType JSON mode)
    — a genuinely different provider/model family, per EXPERIMENT_PROTOCOL.md
    §5.6's actual motivation (see executor/README.md's "known limitation"
    note, now resolved).
  - RateLimitedLLMClient — wraps any of the above, pacing calls to stay
    under a provider's observed rate limit (found the hard way: Gemini's
    free tier is 20 req/min for gemini-3.6-flash — a burst of smoke-test
    calls exhausted it and every subsequent call came back HTTP 429). This
    is deliberate PACING, not a substitute for the retry/backoff inside
    each real client — EXPERIMENT_PROTOCOL.md's "retry policy =
    infrastructure failure only" still needs per-call backoff for the
    occasional 429 that pacing alone doesn't prevent (e.g. shared quota).
  - FakeLLMClient — deterministic, injectable canned responses, no network
    — proves the HARNESS mechanics (routing, gating, evidence capture,
    metrics wiring) without claiming any real experimental result. Mirrors
    this project's existing injection convention (HL7FhirValidatorCli's
    'run', InstanceValidationService's 'transport').
"""
import json
import re
import time
from typing import Any, Callable, Dict, Optional, Protocol

import httpx

from experiment.executor.models import ExecutionConfig, LLMCallRecord

# Matches Gemini's textual "...Please retry in 53.722936445s." suggestion —
# there's no standard Retry-After header on this API's 429 body, only this
# sentence, so this is the provider-specific fallback (checked after the
# standard header, which OpenAI's real 429s do carry).
_RETRY_IN_SECONDS_RE = re.compile(r"retry in (\d+(?:\.\d+)?)s", re.IGNORECASE)


def _retry_after_seconds(resp: Any) -> Optional[float]:
    """Best-effort extraction of a provider-suggested wait before retrying —
    checked in the retry loop so a 429's own guidance is honored instead of
    guessed at. Returns None when no hint is present (caller falls back to
    ExecutionConfig's exponential backoff)."""
    header = getattr(resp, "headers", None)
    if header is not None:
        value = header.get("Retry-After") if hasattr(header, "get") else None
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                pass
    text = getattr(resp, "text", "") or ""
    match = _RETRY_IN_SECONDS_RE.search(text)
    if match:
        return float(match.group(1))
    return None


def _sleep_before_retry(
    config: ExecutionConfig, attempt: int, suggested_seconds: Optional[float], sleep: Callable[[float], None],
) -> None:
    """EXPERIMENT_PROTOCOL.md: 'retry policy = infrastructure failure only' —
    retries exist for transient infra failures (429/5xx/timeout), and a
    retry that fires again immediately with no wait is not a real retry
    policy for a rate limit. Honors the provider's own suggested wait when
    present; otherwise exponential backoff from ExecutionConfig, capped.
    'sleep' is injected (real time.sleep by default) so tests never pay for
    real backoff delays."""
    if suggested_seconds is not None:
        delay = min(suggested_seconds, config.retry_backoff_max_seconds)
    else:
        delay = min(config.retry_backoff_base_seconds * (2 ** (attempt - 1)), config.retry_backoff_max_seconds)
    if delay > 0:
        sleep(delay)


class LLMClient(Protocol):
    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMCallRecord:
        """Single call, JSON-object response expected. Never raises on a
        malformed/empty LLM response — that is itself evidence (LLMCallRecord.error),
        not a harness crash; the caller decides how to score a failed call."""
        ...


class OpenAIHttpLLMClient:
    def __init__(self, config: ExecutionConfig, api_key: str, http_get: Callable[..., Any] = httpx.post,
                 sleep: Callable[[float], None] = time.sleep):
        self._config = config
        self._api_key = api_key
        self._post = http_get  # injectable for tests, mirrors this project's transport-injection convention
        self._sleep = sleep    # injectable so retry-backoff tests never pay for a real delay

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMCallRecord:
        last_error: Optional[str] = None
        total_attempts = self._config.max_retries + 1
        for attempt in range(1, total_attempts + 1):  # +1 initial try, +max_retries retries
            try:
                payload: Dict[str, Any] = {
                    "model": self._config.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": self._config.temperature,
                    "response_format": {"type": "json_object"},
                }
                if self._config.seed is not None:
                    payload["seed"] = self._config.seed
                resp = self._post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=payload, timeout=self._config.timeout_seconds,
                )
                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}: {resp.text[:500]}"
                    if attempt < total_attempts:
                        _sleep_before_retry(self._config, attempt, _retry_after_seconds(resp), self._sleep)
                    continue
                body = resp.json()
                text = body["choices"][0]["message"]["content"]
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as e:
                    return LLMCallRecord(
                        system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text=text,
                        parsed=None, model=body.get("model", self._config.model), usage=body.get("usage", {}),
                        attempt=attempt, error=f"resposta não é JSON válido: {e}",
                    )
                return LLMCallRecord(
                    system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text=text,
                    parsed=parsed, model=body.get("model", self._config.model), usage=body.get("usage", {}),
                    attempt=attempt,
                )
            except httpx.TimeoutException:
                last_error = "timeout"
                if attempt < total_attempts:
                    _sleep_before_retry(self._config, attempt, None, self._sleep)
            except httpx.HTTPError as e:
                last_error = f"erro de transporte: {e}"
                if attempt < total_attempts:
                    _sleep_before_retry(self._config, attempt, None, self._sleep)
        return LLMCallRecord(
            system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text="",
            parsed=None, model=self._config.model, attempt=total_attempts, error=last_error,
        )


class GeminiHttpLLMClient:
    """Google Generative Language API (generativelanguage.googleapis.com/v1beta),
    API-key-via-query-param auth (AI Studio style, not Vertex/OAuth) — same
    plain-httpx convention as OpenAIHttpLLMClient, for the same reason (no SDK
    dependency for a single call shape). system_prompt goes in
    `systemInstruction`, not folded into the user turn — this API supports it
    natively, unlike squashing both into one 'messages' array.

    Confirmed live (2026-08-25): models/gemini-2.5-flash returns HTTP 404
    ("no longer available to new users") for this key; models/gemini-3.6-flash
    is the current, working, provider-recommended flash-tier model — pin via
    ExecutionConfig.model, never hardcoded here. Also confirmed live: the
    free tier's 20 req/min cap for gemini-3.6-flash — see RateLimitedLLMClient
    above; wrap this client with it for any real run.

    Some responses include 'thought' parts (internal reasoning, distinct from
    the visible answer, reported separately in usageMetadata.thoughtsTokenCount)
    interleaved in candidates[0].content.parts — text extraction skips any part
    with thought=True and joins the rest, rather than assuming parts[0] is
    always the answer.
    """

    def __init__(self, config: ExecutionConfig, api_key: str, http_get: Callable[..., Any] = httpx.post,
                 sleep: Callable[[float], None] = time.sleep):
        self._config = config
        self._api_key = api_key
        self._post = http_get  # injectable for tests, mirrors OpenAIHttpLLMClient
        self._sleep = sleep    # injectable so retry-backoff tests never pay for a real delay

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMCallRecord:
        last_error: Optional[str] = None
        total_attempts = self._config.max_retries + 1
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._config.model}:generateContent"
        )
        for attempt in range(1, total_attempts + 1):  # +1 initial try, +max_retries retries
            try:
                generation_config: Dict[str, Any] = {
                    "temperature": self._config.temperature,
                    "responseMimeType": "application/json",
                }
                if self._config.seed is not None:
                    generation_config["seed"] = self._config.seed
                payload: Dict[str, Any] = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": generation_config,
                }
                resp = self._post(
                    url, params={"key": self._api_key}, json=payload, timeout=self._config.timeout_seconds,
                )
                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}: {resp.text[:500]}"
                    if attempt < total_attempts:
                        _sleep_before_retry(self._config, attempt, _retry_after_seconds(resp), self._sleep)
                    continue
                body = resp.json()
                model_used = body.get("modelVersion", self._config.model)
                usage = body.get("usageMetadata", {})
                candidates = body.get("candidates") or []
                if not candidates:
                    last_error = f"resposta sem candidates: {json.dumps(body)[:500]}"
                    if attempt < total_attempts:
                        _sleep_before_retry(self._config, attempt, None, self._sleep)
                    continue
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as e:
                    return LLMCallRecord(
                        system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text=text,
                        parsed=None, model=model_used, usage=usage,
                        attempt=attempt, error=f"resposta não é JSON válido: {e}",
                    )
                return LLMCallRecord(
                    system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text=text,
                    parsed=parsed, model=model_used, usage=usage, attempt=attempt,
                )
            except httpx.TimeoutException:
                last_error = "timeout"
                if attempt < total_attempts:
                    _sleep_before_retry(self._config, attempt, None, self._sleep)
            except httpx.HTTPError as e:
                last_error = f"erro de transporte: {e}"
                if attempt < total_attempts:
                    _sleep_before_retry(self._config, attempt, None, self._sleep)
        return LLMCallRecord(
            system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text="",
            parsed=None, model=self._config.model, attempt=total_attempts, error=last_error,
        )


class RateLimitedLLMClient:
    """Paces calls to an inner LLMClient at (at most) ExecutionConfig.
    requests_per_minute — found necessary the hard way: Gemini's free tier
    caps gemini-3.6-flash at 20 req/min, and a handful of consecutive smoke
    runs exhausted it, turning every subsequent call into an HTTP 429. This
    is explicit pacing BEFORE the call, distinct from the inner client's own
    retry/backoff AFTER a 429 — a slow, steady drip that stays under quota,
    rather than a burst that trips it and then waits it out. Single-
    threaded/sequential by design (the executor runs cases one at a time,
    never concurrently) — a simple 'sleep until enough time has passed
    since the last call' is enough, no token-bucket machinery needed."""

    def __init__(self, inner: LLMClient, requests_per_minute: float, sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], float] = time.monotonic):
        assert requests_per_minute > 0, "requests_per_minute deve ser positivo"
        self._inner = inner
        self._min_interval = 60.0 / requests_per_minute
        self._sleep = sleep
        self._now = now
        self._last_call: Optional[float] = None

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMCallRecord:
        if self._last_call is not None:
            elapsed = self._now() - self._last_call
            remaining = self._min_interval - elapsed
            if remaining > 0:
                self._sleep(remaining)
        self._last_call = self._now()
        return self._inner.complete_json(system_prompt, user_prompt)


class FakeLLMClient:
    """canned: user_prompt (exact string) -> parsed dict to 'return'. Deliberately
    keyed by exact prompt text, not a slot/case id — a harness bug that changes
    the prompt without the test noticing is exactly what this should catch."""

    def __init__(self, canned: Dict[str, Dict[str, Any]], default: Optional[Dict[str, Any]] = None):
        self._canned = canned
        self._default = default
        self.calls = []  # preserved for test assertions

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMCallRecord:
        self.calls.append((system_prompt, user_prompt))
        parsed = self._canned.get(user_prompt, self._default)
        if parsed is None:
            return LLMCallRecord(
                system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text="",
                parsed=None, model="fake", error="FakeLLMClient: nenhuma resposta enlatada para este prompt",
            )
        return LLMCallRecord(
            system_prompt=system_prompt, user_prompt=user_prompt, raw_response_text=json.dumps(parsed),
            parsed=parsed, model="fake",
        )
