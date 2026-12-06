#!/usr/bin/env python3
"""Agentic transport: model calls as task folders that subscription agent CLIs answer, instead of API calls.

config.json:
    "transport": "api" | "tasks"          (env JOURNAL_TRANSPORT overrides)
    "agents": {"reviewers": ["claude-opus", "gemini", "gpt"], "editor": "claude-opus", "screener": "claude-sonnet"},
    "harnesses": {"claude-opus": {"cli": "claude", "model": "opus"}, ...}     (defaults below)

In tasks mode journal.llm() does not call a model. It looks for tasks/<sid>/<task>/reply.json; if there is one it
is validated against the schema and returned, exactly as an API reply would be, so the same convergence and
decision code runs. If there is none, the task folder is written (system.md, prompt.md, schema.json, task.json)
and the call raises Pending. Re-running the same step once the replies exist completes it. The task name carries a
hash of the system prompt, prompt and schema, so a reply can only be used for the exact prompt it answered.

The worker (`python tasks.py run`) answers pending tasks with the agent CLIs on the machine (Claude Code, Antigravity,
Codex), each told to reply with JSON only and given no tools, and records which harness and model answered in run.json.

Usage:
  tasks.py list            # pending and answered tasks
  tasks.py run [--only ID] # answer pending tasks with the configured harnesses
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from records import ROOT

DEFAULT_HARNESSES = {
    "claude-opus": {"cli": "claude", "model": "opus"},
    "claude-sonnet": {"cli": "claude", "model": "sonnet"},
    "gemini": {"cli": "agy", "model": "gemini-4-neon-high"},
    "claude-opus-agy": {"cli": "agy", "model": "claude-opus-5-5-high"},
    "gpt": {"cli": "codex", "model": None},
    # Hermes, on a subscription provider (commandcode); its default provider is OpenRouter, which is billed.
    "glm": {"cli": "hermes", "model": "zai-org/GLM-5.3", "provider": "custom"},
    "kimi": {"cli": "hermes", "model": "moonshotai/Kimi-K2.7-Code", "provider": "custom"},
    "qwen": {"cli": "hermes", "model": "Qwen/Qwen3.8-Max", "provider": "custom"},
}
TASKS = ROOT / "tasks"


class Pending(Exception):
    """The call was written as a task and awaits an agent's reply."""
    def __init__(self, path):
        super().__init__(f"awaiting agent reply: {path}")
        self.path = path


def model_cfg():
    return json.loads((ROOT / "config.json").read_text())


def transport(cfg=None):
    cfg = cfg if cfg is not None else model_cfg()
    return os.environ.get("JOURNAL_TRANSPORT") or cfg.get("transport", "api")


def models_for(role, cfg):
    """The model ids (api) or agent labels (tasks) for a role: reviewers (list), editor, screener."""
    if transport(cfg) == "tasks":
        agents = cfg.get("agents") or {}
        if role in agents:
            return agents[role]
    return cfg[role]


def task_dir(sid, purpose, label, system, prompt, schema):
    h = hashlib.sha256(json.dumps([system, prompt, schema], ensure_ascii=False).encode()).hexdigest()[:10]
    return TASKS / sid / f"{purpose}-{re.sub(r'[^\w.-]', '_', label)}-{h}"


def validate(reply, schema):
    import jsonschema
    jsonschema.validate(reply, schema)


def call(label, system, prompt, schema, *, sid, purpose):
    d = task_dir(sid, purpose, label, system, prompt, schema)
    reply = d / "reply.json"
    if reply.exists():
        data = json.loads(reply.read_text(), strict=False)
        if schema:
            validate(data, schema)
        return data
    d.mkdir(parents=True, exist_ok=True)
    (d / "system.md").write_text(system)
    (d / "prompt.md").write_text(prompt)
    (d / "schema.json").write_text(json.dumps(schema or {}, indent=2))
    (d / "task.json").write_text(json.dumps({"sid": sid, "purpose": purpose, "agent": label,
                                             "created": datetime.datetime.now().isoformat(timespec="seconds")},
                                            indent=2))
    raise Pending(d)


def run_info(sid, purpose, label):
    """run.json of the answered task, for the report's record of which harness and model refereed."""
    for d in sorted((TASKS / sid).glob(f"{purpose}-{re.sub(r'[^\w.-]', '_', label)}-*")):
        if (d / "run.json").exists():
            return json.loads((d / "run.json").read_text())
    return None


# ---------------------------------------------------------------- worker

INSTRUCT = ("Reply with a single JSON object that conforms to the schema given, and nothing else: no prose, "
            "no code fences. Do not use tools, files or the web; everything you need is in this message.")


def extract_json(text):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    start = text.find("{")
    return json.loads(text[start:text.rfind("}") + 1], strict=False)


def command(h, system, prompt, schema, work):
    """The CLI invocation for a harness. Returns (argv, stdin, reader) where reader(stdout) gives the reply."""
    sch = work / "schema.json"
    sch.write_text(json.dumps(schema))
    if h["cli"] == "claude":
        argv = ["claude", "-p", "--model", h["model"], "--output-format", "json", "--tools", "",
                "--json-schema", json.dumps(schema), "--system-prompt", system + "\n\n" + INSTRUCT]

        def read(out):
            o = json.loads(out)
            return o.get("structured_output") or extract_json(o.get("result", ""))
        return argv, prompt, read
    full = f"{system}\n\n{INSTRUCT}\n\nSCHEMA:\n{json.dumps(schema)}\n\n{prompt}"
    if h["cli"] == "agy":
        # agy ignores stdin, and a 90 KB manuscript is too long for one argument: the task goes in a file.
        (work / "TASK.md").write_text(full)
        argv = ["agy", "-p=Read the file TASK.md in the current directory. It contains your whole task. Do what "
                "it says and reply with the JSON object only.", "--print-timeout", "30m", "--output-format", "json",
                "--json-schema", str(sch)] + (["--model", h["model"]] if h.get("model") else [])

        def read(out):
            o = json.loads(out)
            r = o.get("structured_output") or o.get("response")
            return r if isinstance(r, dict) else extract_json(r)
        return argv, None, read
    if h["cli"] == "hermes":
        (work / "TASK.md").write_text(full)
        argv = ["hermes", "-z", "Read the file TASK.md in the current directory. It contains your whole task. Do "
                "what it says and reply with the JSON object only.", "-m", h["model"]] + \
               (["--provider", h["provider"]] if h.get("provider") else [])
        return argv, None, extract_json
    if h["cli"] == "codex":
        from journal import strict_schema
        sch.write_text(json.dumps(strict_schema(schema)))
        out = work / "last.txt"
        argv = ["codex", "exec", "--sandbox", "read-only", "--skip-git-repo-check", "-C", str(work),
                "--output-schema", str(sch), "-o", str(out)] + (["-m", h["model"]] if h.get("model") else []) + ["-"]
        return argv, full, lambda _: extract_json(out.read_text())
    raise SystemExit(f"unknown cli {h['cli']}")


def pending():
    return sorted(p.parent for p in TASKS.glob("*/*/task.json") if not (p.parent / "reply.json").exists())


def answer(d, cfg, runner=subprocess.run):
    t = json.loads((d / "task.json").read_text())
    h = {**DEFAULT_HARNESSES, **(cfg.get("harnesses") or {})}[t["agent"]]
    schema = json.loads((d / "schema.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:  # an empty working directory: nothing for the agent to read
        argv, stdin, read = command(h, (d / "system.md").read_text(), (d / "prompt.md").read_text(), schema,
                                    Path(tmp))
        started = datetime.datetime.now()
        env = None
        if h["cli"] == "claude":  # run as a plain CLI session, not as a child of a desktop or SDK session
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("CLAUDE", "ANTHROPIC_BASE_URL")) and k != "CLAUDECODE"}
        proc = runner(argv, input=stdin, capture_output=True, text=True, cwd=tmp, env=env)
        if proc.returncode:
            raise RuntimeError(f"{t['agent']} failed ({proc.returncode}): {proc.stderr.strip()[-1500:]}")
        reply = read(proc.stdout)
    if schema:
        validate(reply, schema)
    (d / "reply.json").write_text(json.dumps(reply, indent=2, ensure_ascii=False) + "\n")
    (d / "run.json").write_text(json.dumps({"harness": h["cli"], "model": h.get("model") or "default",
                                            "agent": t["agent"], "started": started.isoformat(timespec="seconds"),
                                            "seconds": round((datetime.datetime.now() - started).total_seconds())},
                                           indent=2) + "\n")
    return reply


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "run"])
    ap.add_argument("--only", help="submission id")
    a = ap.parse_args(argv)
    cfg = model_cfg()
    todo = [d for d in pending() if not a.only or d.parent.name == a.only]
    if a.cmd == "list":
        for d in sorted(TASKS.glob("*/*/task.json")):
            print(("answered " if (d.parent / "reply.json").exists() else "pending  ") + str(d.parent.relative_to(ROOT)))
        return
    sys.exit(1 if run_parallel(todo, cfg) else 0)


def harness_of(d, cfg):
    agent = json.loads((d / "task.json").read_text())["agent"]
    return {**DEFAULT_HARNESSES, **(cfg.get("harnesses") or {})}[agent]["cli"]


def run_parallel(todo, cfg, answer_fn=None):
    """Answer tasks with one thread per CLI: different subscriptions run at once, while each CLI answers its
    own tasks one at a time (so one subscription is not hit with several long prompts at once).
    Returns the number of failed tasks."""
    from concurrent.futures import ThreadPoolExecutor
    answer_fn = answer_fn or answer
    queues = {}
    for d in todo:
        queues.setdefault(harness_of(d, cfg), []).append(d)

    def work(ds):
        failed = 0
        for d in ds:
            print(f"  {d.relative_to(ROOT)} ...", flush=True)
            try:
                answer_fn(d, cfg)
                print(f"    done {d.name}", flush=True)
            except Exception as exc:  # keep going: one harness down should not stop the others
                failed += 1
                print(f"    FAILED {d.name}: {exc}", flush=True)
        return failed
    if not queues:
        return 0
    with ThreadPoolExecutor(len(queues)) as ex:
        return sum(ex.map(work, queues.values()))


if __name__ == "__main__":
    main()
