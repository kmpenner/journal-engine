import json
import subprocess

import pytest

import journal


def test_budget_refusal_never_calls_llm(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(journal, "month_spend", lambda month=None: 49.99)
    monkeypatch.setattr(journal, "config", lambda: ({}, {"monthly_budget_usd": 50}))
    with pytest.raises(journal.Refused) as exc:
        journal.llm("openrouter/anthropic/claude-opus-5.5", "sys", "prompt", sid="2026-0001", purpose="editor")
    assert exc.value.code == 3
    assert calls == []


def test_parse_usage_from_stderr():
    tokens = journal.parse_usage("Token usage: 1200 input, 340 output")
    assert tokens == (1200, 340) or tokens["input"] == 1200
