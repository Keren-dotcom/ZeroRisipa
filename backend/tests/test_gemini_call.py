"""How generation talks to Gemini: model fallback, time budget and the error the user sees.
These tests use a fake Gemini client and don't need the database."""

import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from google.genai import errors

from app.services import gemini_recipes

ANSWER = {"recipes": []}


def _api_error(code: int, status: str, message: str) -> errors.APIError:
    payload = {"error": {"code": code, "message": message, "status": status}}
    return (errors.ClientError if code < 500 else errors.ServerError)(code, payload)


class FakeClient:
    """Answers each generate_content call with the next item of `script` (an exception is raised)."""

    def __init__(self, script: list) -> None:
        self.script = list(script)
        self.calls: list[tuple[str, object]] = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, model, contents, config):
        self.calls.append((model, config.thinking_config))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=json.dumps(item))


@pytest.fixture
def fake_client(monkeypatch):
    def install(script: list) -> FakeClient:
        fake = FakeClient(script)
        monkeypatch.setattr(gemini_recipes.genai, "Client", lambda **kwargs: fake)
        return fake

    return install


def test_first_model_answers(fake_client) -> None:
    fake = fake_client([ANSWER])
    assert gemini_recipes._ask_gemini("key", "prompt").recipes == []
    assert [m for m, _ in fake.calls] == [gemini_recipes.GEMINI_MODELS[0]]
    assert fake.calls[0][1] is not None  # thinking kept to a minimum


def test_falls_back_to_next_model(fake_client) -> None:
    fake = fake_client([_api_error(404, "NOT_FOUND", "model not found"), ANSWER])
    gemini_recipes._ask_gemini("key", "prompt")
    assert [m for m, _ in fake.calls] == gemini_recipes.GEMINI_MODELS[:2]


def test_retries_without_thinking_when_rejected(fake_client) -> None:
    fake = fake_client([_api_error(400, "INVALID_ARGUMENT", "thinking_level is not supported"), ANSWER])
    gemini_recipes._ask_gemini("key", "prompt")
    model = gemini_recipes.GEMINI_MODELS[0]
    assert [m for m, _ in fake.calls] == [model, model]
    assert fake.calls[1][1] is None


def test_invalid_key_stops_at_once(fake_client) -> None:
    fake = fake_client([_api_error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.")])
    with pytest.raises(HTTPException) as exc:
        gemini_recipes._ask_gemini("key", "prompt")
    assert exc.value.status_code == 503
    assert "GEMINI_API_KEY" in exc.value.detail
    assert len(fake.calls) == 1


def test_timeout_stops_at_once_with_a_short_message(fake_client) -> None:
    deadline = _api_error(504, "DEADLINE_EXCEEDED", "Deadline expired before operation could complete.")
    fake = fake_client([deadline])
    with pytest.raises(HTTPException) as exc:
        gemini_recipes._ask_gemini("key", "prompt")
    assert len(fake.calls) == 1  # slower models are not tried: the user would only wait more
    assert exc.value.status_code == 504
    assert exc.value.detail == gemini_recipes.MSG_TIMEOUT  # no raw Google error for the user


def test_quota_errors_say_busy(fake_client) -> None:
    quota = _api_error(429, "RESOURCE_EXHAUSTED", "Quota exceeded")
    fake_client([quota] * len(gemini_recipes.GEMINI_MODELS))
    with pytest.raises(HTTPException) as exc:
        gemini_recipes._ask_gemini("key", "prompt")
    assert exc.value.detail == gemini_recipes.MSG_BUSY


def test_stops_when_time_budget_is_used(fake_client, monkeypatch) -> None:
    clock = iter([0, 0, 22, 22, 22, 22])  # the first attempt "takes" 22 s of the 25 s budget
    monkeypatch.setattr(gemini_recipes.time, "monotonic", lambda: next(clock, 22))
    fake = fake_client([_api_error(500, "INTERNAL", "Internal error")])
    with pytest.raises(HTTPException) as exc:
        gemini_recipes._ask_gemini("key", "prompt")
    assert len(fake.calls) == 1  # 3 s left is not enough for another model
    assert exc.value.status_code == 502

