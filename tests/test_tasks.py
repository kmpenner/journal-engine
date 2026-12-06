import json
import subprocess

import pytest

import journal
import tasks

SCHEMA = journal.REVIEW_SCHEMA
REPLY = {"summary": "s", "strengths": [], "weaknesses": [], "originality": 7, "soundness": 7, "clarity": 7,
         "significance": 7, "recommendation": "minor_revisions"}


@pytest.fixture
def tdir(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "TASKS", tmp_path / "tasks")
    return tmp_path / "tasks"


def test_call_writes_task_then_returns_validated_reply(tdir):
    with pytest.raises(tasks.Pending) as p:
        tasks.call("gemini", "SYS", "PROMPT", SCHEMA, sid="2026-0009", purpose="review")
    d = p.value.path
    assert (d / "prompt.md").read_text() == "PROMPT" and (d / "system.md").read_text() == "SYS"
    assert json.loads((d / "schema.json").read_text()) == SCHEMA
    assert [x for x in tasks.pending()] == [d]
    (d / "reply.json").write_text(json.dumps(REPLY))
    assert tasks.call("gemini", "SYS", "PROMPT", SCHEMA, sid="2026-0009", purpose="review") == REPLY
    assert tasks.pending() == []


def test_reply_for_another_prompt_is_not_reused(tdir):
    with pytest.raises(tasks.Pending) as p:
        tasks.call("gpt", "SYS", "A", SCHEMA, sid="x", purpose="review")
    (p.value.path / "reply.json").write_text(json.dumps(REPLY))
    with pytest.raises(tasks.Pending):
        tasks.call("gpt", "SYS", "B", SCHEMA, sid="x", purpose="review")


def test_invalid_reply_is_rejected(tdir):
    with pytest.raises(tasks.Pending) as p:
        tasks.call("gpt", "S", "P", SCHEMA, sid="x", purpose="review")
    (p.value.path / "reply.json").write_text(json.dumps({**REPLY, "recommendation": "maybe"}))
    with pytest.raises(Exception):
        tasks.call("gpt", "S", "P", SCHEMA, sid="x", purpose="review")


@pytest.mark.parametrize("agent,stdout", [
    ("claude-opus", json.dumps({"result": "", "structured_output": REPLY})),
    ("gemini", json.dumps({"status": "SUCCESS", "response": "```json\n" + json.dumps(REPLY) + "\n```"})),
    ("gpt", ""),
    ("glm", "Here it is:\n" + json.dumps(REPLY)),
])
def test_worker_answers_each_harness(tdir, agent, stdout):
    with pytest.raises(tasks.Pending) as p:
        tasks.call(agent, "SYS", "PROMPT", SCHEMA, sid="x", purpose="review")
    seen = {}

    def runner(argv, input, **kw):
        seen["argv"], seen["input"] = argv, input
        if argv[0] == "codex":
            out = argv[argv.index("-o") + 1]
            open(out, "w").write(json.dumps(REPLY))
            assert "additionalProperties" in open(argv[argv.index("--output-schema") + 1]).read()
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    assert tasks.answer(p.value.path, {}, runner=runner) == REPLY
    run = json.loads((p.value.path / "run.json").read_text())
    assert run["agent"] == agent and run["harness"] == seen["argv"][0]
    assert "PROMPT" in (seen["input"] or "") or agent in ("gemini", "glm")
    if agent == "claude-opus":
        assert seen["argv"][seen["argv"].index("--tools") + 1] == ""
    assert tasks.run_info("x", "review", agent)["harness"] == seen["argv"][0]


def test_models_for_uses_agents_only_in_tasks_mode(monkeypatch):
    cfg = {"transport": "tasks", "reviewers": ["openrouter/a"], "agents": {"reviewers": ["claude-opus", "gemini"]}}
    monkeypatch.delenv("JOURNAL_TRANSPORT", raising=False)
    assert tasks.models_for("reviewers", cfg) == ["claude-opus", "gemini"]
    monkeypatch.setenv("JOURNAL_TRANSPORT", "api")
    assert tasks.models_for("reviewers", cfg) == ["openrouter/a"]


def test_workflows_wire_the_tasks_route():
    import yaml
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    rv = yaml.safe_load((root / ".github/workflows/review.yml").read_text())
    assert "transport" in rv[True]["workflow_call"]["inputs"]
    text = (root / ".github/workflows/review.yml").read_text()
    assert "awaiting-agent" in text and "pending.json" in text
    assert "awaiting-agent" in (root / ".github/workflows/stalled.yml").read_text()
    caller = yaml.safe_load((root / "template/workflows/review.yml").read_text())
    assert "transport" in caller["jobs"]["run"]["with"]
    assert subprocess.run(["bash", "-n", str(root / "scripts/agent_worker.sh")]).returncode == 0


def test_run_parallel_one_thread_per_cli(tdir):
    import threading
    ds = []
    for agent, prompt in [("gemini", "A"), ("gemini", "B"), ("gpt", "A"), ("glm", "A")]:
        with pytest.raises(tasks.Pending) as p:
            tasks.call(agent, "S", prompt, SCHEMA, sid="x", purpose="review")
        ds.append(p.value.path)
    seen, lock = [], threading.Lock()

    def fake(d, cfg):
        with lock:
            seen.append((tasks.harness_of(d, cfg), threading.current_thread().name))
        if "gpt" in d.name:
            raise RuntimeError("down")
    tasks.TASKS.mkdir(exist_ok=True)
    monkey_root = tdir.parent
    old = tasks.ROOT
    tasks.ROOT = monkey_root
    try:
        assert tasks.run_parallel(ds, {}, answer_fn=fake) == 1
    finally:
        tasks.ROOT = old
    assert len(seen) == 4
    threads = {}
    for cli, t in seen:
        threads.setdefault(cli, set()).add(t)
    assert all(len(v) == 1 for v in threads.values())
