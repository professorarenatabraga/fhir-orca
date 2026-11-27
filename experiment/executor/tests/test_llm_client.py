# experiment/executor/tests/test_llm_client.py
"""
Unit tests for the real-provider LLMClient adapters (llm_client.py) —
never a live network call: `http_get` is injected exactly like
HL7FhirValidatorCli's 'run'/InstanceValidationService's 'transport', so
these prove the request-shape/response-parsing contract deterministically.
GeminiHttpLLMClient's shape was cross-checked against a real, live
generateContent call (2026-08-25) before this test was written — the
canned response bodies below mirror what that call actually returned,
not a guess at Google's documented shape.
"""
import json

import httpx
import pytest

from experiment.executor.llm_client import GeminiHttpLLMClient, OpenAIHttpLLMClient, RateLimitedLLMClient
from experiment.executor.models import ExecutionConfig, LLMCallRecord


class _FakeResponse:
    def __init__(self, status_code: int, body):
        self.status_code = status_code
        self._body = body
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        return self._body if not isinstance(self._body, str) else json.loads(self._body)


def _config(**overrides) -> ExecutionConfig:
    base = dict(provider="gemini", model="gemini-3.6-flash", temperature=0.0, seed=1,
                max_retries=2, timeout_seconds=30.0, prompt_version="dev-1")
    base.update(overrides)
    return ExecutionConfig(**base)


# ---------- OpenAIHttpLLMClient ----------

def test_openai_client_happy_path_returns_parsed_json():
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, headers, json, timeout))
        return _FakeResponse(200, {
            "model": "gpt-4o-mini-2024-07-18",
            "choices": [{"message": {"content": '{"answer": "42"}'}}],
            "usage": {"total_tokens": 10},
        })

    client = OpenAIHttpLLMClient(_config(provider="openai", model="gpt-4o-mini"), api_key="sk-fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed == {"answer": "42"}
    assert record.error is None
    assert record.model == "gpt-4o-mini-2024-07-18"
    assert record.attempt == 1
    url, headers, payload, _ = calls[0]
    assert headers["Authorization"] == "Bearer sk-fake"
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["seed"] == 1


def test_openai_client_malformed_json_reports_error_not_crash():
    def fake_post(*a, **k):
        return _FakeResponse(200, {"model": "gpt-4o-mini", "choices": [{"message": {"content": "not json"}}]})

    client = OpenAIHttpLLMClient(_config(provider="openai", model="gpt-4o-mini"), api_key="sk-fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed is None
    assert "não é JSON válido" in record.error


def test_openai_client_retries_then_succeeds():
    attempts = {"n": 0}
    sleeps = []

    def fake_post(*a, **k):
        attempts["n"] += 1
        if attempts["n"] < 2:
            return _FakeResponse(500, "server error")
        return _FakeResponse(200, {"model": "gpt-4o-mini", "choices": [{"message": {"content": "{}"}}]})

    client = OpenAIHttpLLMClient(_config(provider="openai", model="gpt-4o-mini", max_retries=2),
                                  api_key="sk-fake", http_get=fake_post, sleep=sleeps.append)
    record = client.complete_json("system", "user")

    assert record.parsed == {}
    assert record.attempt == 2
    assert attempts["n"] == 2
    assert sleeps == [2.0]  # retry_backoff_base_seconds * 2**(1-1), never real time.sleep in a test


def test_openai_client_exhausts_retries_reports_last_error():
    def fake_post(*a, **k):
        return _FakeResponse(429, "rate limited")

    client = OpenAIHttpLLMClient(_config(provider="openai", model="gpt-4o-mini", max_retries=1),
                                  api_key="sk-fake", http_get=fake_post, sleep=lambda s: None)
    record = client.complete_json("system", "user")

    assert record.parsed is None
    assert "HTTP 429" in record.error


def test_openai_client_honors_retry_after_header_over_backoff():
    sleeps = []

    class _RespWithRetryAfter(_FakeResponse):
        def __init__(self):
            super().__init__(429, "slow down")
            self.headers = {"Retry-After": "7"}

    calls = {"n": 0}

    def fake_post(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return _RespWithRetryAfter()
        return _FakeResponse(200, {"model": "gpt-4o-mini", "choices": [{"message": {"content": "{}"}}]})

    client = OpenAIHttpLLMClient(_config(provider="openai", model="gpt-4o-mini", max_retries=1),
                                  api_key="sk-fake", http_get=fake_post, sleep=sleeps.append)
    record = client.complete_json("system", "user")

    assert record.parsed == {}
    assert sleeps == [7.0]  # o header venceu o backoff exponencial (que seria 2.0)


# ---------- GeminiHttpLLMClient ----------

def test_gemini_client_happy_path_returns_parsed_json():
    calls = []

    def fake_post(url, params=None, json=None, timeout=None):
        calls.append((url, params, json, timeout))
        return _FakeResponse(200, {
            "candidates": [{"content": {"parts": [{"text": '{"answer": "42"}'}], "role": "model"}}],
            "usageMetadata": {"promptTokenCount": 5, "totalTokenCount": 8},
            "modelVersion": "gemini-3.6-flash",
        })

    client = GeminiHttpLLMClient(_config(), api_key="AQ.fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed == {"answer": "42"}
    assert record.error is None
    assert record.model == "gemini-3.6-flash"
    url, params, payload, _ = calls[0]
    assert url.endswith("/models/gemini-3.6-flash:generateContent")
    assert params == {"key": "AQ.fake"}
    assert payload["systemInstruction"] == {"parts": [{"text": "system"}]}
    assert payload["contents"] == [{"role": "user", "parts": [{"text": "user"}]}]
    assert payload["generationConfig"]["responseMimeType"] == "application/json"
    assert payload["generationConfig"]["seed"] == 1


def test_gemini_client_skips_thought_parts_when_extracting_text():
    def fake_post(*a, **k):
        return _FakeResponse(200, {
            "candidates": [{"content": {"parts": [
                {"text": "internal reasoning, not the answer", "thought": True},
                {"text": '{"answer": "ok"}'},
            ]}}],
            "usageMetadata": {"thoughtsTokenCount": 140},
            "modelVersion": "gemini-3.6-flash",
        })

    client = GeminiHttpLLMClient(_config(), api_key="AQ.fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed == {"answer": "ok"}
    assert record.usage["thoughtsTokenCount"] == 140


def test_gemini_client_404_deprecated_model_reports_error_not_crash():
    def fake_post(*a, **k):
        return _FakeResponse(404, json.dumps({
            "error": {"code": 404, "message": "This model models/gemini-2.5-flash is no longer "
                                               "available to new users. Please update your code to "
                                               "use models/gemini-3.6-flash for the latest features."}
        }))

    client = GeminiHttpLLMClient(_config(model="gemini-2.5-flash", max_retries=0), api_key="AQ.fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed is None
    assert "HTTP 404" in record.error
    assert "gemini-3.6-flash" in record.error


def test_gemini_client_malformed_json_reports_error_not_crash():
    def fake_post(*a, **k):
        return _FakeResponse(200, {
            "candidates": [{"content": {"parts": [{"text": "not json"}]}}],
            "modelVersion": "gemini-3.6-flash",
        })

    client = GeminiHttpLLMClient(_config(), api_key="AQ.fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed is None
    assert "não é JSON válido" in record.error


def test_gemini_client_no_candidates_retries_then_fails_cleanly():
    def fake_post(*a, **k):
        return _FakeResponse(200, {"candidates": [], "modelVersion": "gemini-3.6-flash"})

    client = GeminiHttpLLMClient(_config(max_retries=0), api_key="AQ.fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed is None
    assert "sem candidates" in record.error


def test_gemini_client_timeout_reports_error_not_crash():
    def fake_post(*a, **k):
        raise httpx.TimeoutException("timed out")

    client = GeminiHttpLLMClient(_config(max_retries=0), api_key="AQ.fake", http_get=fake_post)
    record = client.complete_json("system", "user")

    assert record.parsed is None
    assert record.error == "timeout"


def test_gemini_client_429_honors_provider_suggested_wait_text_then_recovers():
    """Reproduz literalmente o formato observado ao vivo (2026-08-25) — sem
    header Retry-After, só a frase 'Please retry in Ns.' no corpo do 429."""
    sleeps = []
    calls = {"n": 0}

    def fake_post(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return _FakeResponse(429, json.dumps({"error": {
                "code": 429, "status": "RESOURCE_EXHAUSTED",
                "message": "You exceeded your current quota... Please retry in 12.5s.",
            }}))
        return _FakeResponse(200, {
            "candidates": [{"content": {"parts": [{"text": "{}"}]}}], "modelVersion": "gemini-3.6-flash",
        })

    client = GeminiHttpLLMClient(_config(max_retries=1), api_key="AQ.fake", http_get=fake_post, sleep=sleeps.append)
    record = client.complete_json("system", "user")

    assert record.parsed == {}
    assert record.error is None
    assert sleeps == [12.5]  # honrou o texto do 429, não o backoff exponencial (2.0)


def test_gemini_client_429_persistent_exhausts_retries_without_real_sleep():
    def fake_post(*a, **k):
        return _FakeResponse(429, json.dumps({"error": {
            "code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Please retry in 999s.",
        }}))

    client = GeminiHttpLLMClient(_config(max_retries=2, retry_backoff_max_seconds=5.0),
                                  api_key="AQ.fake", http_get=fake_post, sleep=lambda s: None)
    record = client.complete_json("system", "user")

    assert record.parsed is None
    assert "HTTP 429" in record.error
    assert record.attempt == 3  # 1 inicial + 2 retries, nenhuma sleep real (sleep injetado como no-op)


# ---------- RateLimitedLLMClient ----------

class _CountingInner:
    def __init__(self):
        self.call_count = 0

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMCallRecord:
        self.call_count += 1
        return LLMCallRecord(system_prompt=system_prompt, user_prompt=user_prompt,
                              raw_response_text="{}", parsed={}, model="fake")


def test_rate_limited_client_paces_calls_to_the_configured_interval():
    inner = _CountingInner()
    clock = {"t": 0.0}
    sleeps = []

    def fake_now():
        return clock["t"]

    def fake_sleep(seconds):
        sleeps.append(seconds)
        clock["t"] += seconds  # simula o tempo avançando durante o sleep

    # 30 req/min -> 2s de intervalo mínimo entre chamadas.
    client = RateLimitedLLMClient(inner, requests_per_minute=30, sleep=fake_sleep, now=fake_now)

    client.complete_json("s", "u1")  # primeira chamada: sem espera
    assert sleeps == []

    clock["t"] += 0.5  # só passou 0.5s desde a última chamada (< 2s mínimo)
    client.complete_json("s", "u2")
    assert sleeps == [1.5]  # esperou o restante para completar os 2s

    clock["t"] += 10  # bem mais que o intervalo mínimo
    client.complete_json("s", "u3")
    assert sleeps == [1.5]  # nenhuma espera adicional — já tinha passado tempo suficiente

    assert inner.call_count == 3


def test_rate_limited_client_delegates_result_unchanged():
    inner = _CountingInner()
    client = RateLimitedLLMClient(inner, requests_per_minute=1000, sleep=lambda s: None, now=lambda: 0.0)
    record = client.complete_json("sys", "usr")
    assert record.parsed == {}
    assert record.model == "fake"
