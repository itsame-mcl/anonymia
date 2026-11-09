"""Tests du formateur JSON et du contexte utilisateur."""

import json
import logging

from anonymia.observability import JsonFormatter, configure_logging, current_user_var


def _record(msg: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("anonymia.test", logging.WARNING, __file__, 1, msg, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_extra_fields_are_serialized() -> None:
    line = JsonFormatter().format(_record("injection_attempt_detected", patterns=["a", "b"]))
    payload = json.loads(line)
    assert payload["event"] == "injection_attempt_detected"
    assert payload["level"] == "WARNING"
    assert payload["patterns"] == ["a", "b"]


def test_current_user_is_attached_when_set() -> None:
    token = current_user_var.set("alice")
    try:
        payload = json.loads(JsonFormatter().format(_record("llm_usage", prompt_tokens=12)))
    finally:
        current_user_var.reset(token)
    assert payload["user"] == "alice"
    assert payload["prompt_tokens"] == 12


def test_long_strings_are_truncated() -> None:
    payload = json.loads(JsonFormatter().format(_record("x", blob="a" * 2000)))
    assert len(payload["blob"]) < 600


def test_configure_logging_is_idempotent() -> None:
    root = logging.getLogger()
    before = len(root.handlers)
    configure_logging("INFO")
    after_first = len(root.handlers)
    configure_logging("DEBUG")
    assert len(root.handlers) == after_first
    assert after_first - before in (0, 1)
