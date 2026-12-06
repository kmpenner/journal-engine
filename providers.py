#!/usr/bin/env python3
"""Model providers and endpoints for the `llm` CLI, configured per journal in config.json.

    "providers": {
      "openrouter": {"plugin": "llm-openrouter", "key": "openrouter", "secret": "OPENROUTER_KEY"},
      "gemini":     {"plugin": "llm-gemini",     "key": "gemini",     "secret": "GEMINI_API_KEY"},
      "anthropic":  {"plugin": "llm-anthropic",  "key": "anthropic",  "secret": "ANTHROPIC_API_KEY"},
      "openai":     {"key": "openai", "secret": "OPENAI_API_KEY"},
      "myendpoint": {"base_url": "https://host/v1", "secret": "MYENDPOINT_KEY",
                     "models": ["model-a", "model-b"]}
    }

A provider with `plugin` is installed with pip. One with `base_url` is any OpenAI-compatible endpoint
(Google AI Studio offers one at https://generativelanguage.googleapis.com/v1beta/openai/); its models are
written to llm's extra-openai-models.yaml as "<provider>/<model>". Keys come from environment variables
named by `secret` (in GitHub Actions, repository secrets) and are stored with `llm keys set`.

Usage:
  providers.py setup     # install plugins, set keys, register endpoints (CI); never prints a key
  providers.py check     # which configured model uses which provider, and whether its key is present
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from records import ROOT

# Used when a journal's config.json has no "providers": the setup JDBS has always had.
DEFAULT_PROVIDERS = {
    "openrouter": {"plugin": "llm-openrouter", "key": "openrouter", "secret": "OPENROUTER_KEY"},
    "openai": {"key": "openai", "secret": "OPENAI_API_KEY"},
}


def model_cfg(root=None):
    return json.loads(((root or ROOT) / "config.json").read_text())


def providers(cfg):
    return cfg.get("providers") or DEFAULT_PROVIDERS


def models_in_use(cfg):
    out = list(cfg.get("reviewers") or [])
    for k in ("editor", "screener", "author_default"):
        if cfg.get(k):
            out.append(cfg[k])
    return list(dict.fromkeys(out))


def provider_of(model, cfg):
    """The provider a model id belongs to: its prefix ("openrouter/...", "<endpoint>/...") or a plugin's
    own prefix ("gemini-...", "claude-..."), else the first configured provider."""
    provs = providers(cfg)
    head = model.split("/", 1)[0]
    if head in provs:
        return head
    for name in provs:
        if model.startswith(name):
            return name
    return None


def extra_models(provs):
    """Entries for llm's extra-openai-models.yaml, one per model of each base_url provider."""
    out = []
    for name, p in provs.items():
        if not p.get("base_url"):
            continue
        for m in p.get("models") or []:
            out.append({"model_id": f"{name}/{m}", "model_name": m, "api_base": p["base_url"],
                        "api_key_name": p.get("key", name)})
    return out


def llm_user_dir():
    proc = subprocess.run(["llm", "keys", "path"], capture_output=True, text=True)
    return Path(proc.stdout.strip()).parent if proc.returncode == 0 and proc.stdout.strip() else None


def setup(cfg, env=os.environ, run=subprocess.run):
    provs = providers(cfg)
    plugins = sorted({p["plugin"] for p in provs.values() if p.get("plugin")})
    if plugins:
        run([sys.executable, "-m", "pip", "install", "-q", *plugins], check=True)
    report = []
    for name, p in provs.items():
        value = env.get(p.get("secret", ""), "")
        if value:
            run(["llm", "keys", "set", p.get("key", name), "--value", value], check=True,
                capture_output=True)
        report.append(f"{name}: key {'set' if value else 'MISSING (' + p.get('secret', '?') + ')'}")
    extra = extra_models(provs)
    if extra:
        d = llm_user_dir()
        if d:
            (d / "extra-openai-models.yaml").write_text(yaml.safe_dump(extra, sort_keys=False))
            report.append(f"registered {len(extra)} endpoint model(s)")
    return report


def check(cfg, env=os.environ):
    provs = providers(cfg)
    lines = []
    for m in models_in_use(cfg):
        name = provider_of(m, cfg)
        if not name:
            lines.append(f"{m}: no configured provider")
            continue
        secret = provs[name].get("secret", "")
        lines.append(f"{m}: {name} ({'key present' if env.get(secret) else 'no ' + secret + ' in environment'})")
    return lines


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    cmd = argv[0] if argv else "check"
    cfg = model_cfg()
    if os.environ.get("SECRETS_JSON"):  # GitHub Actions: toJSON(secrets), so any configured secret name works
        env = {**os.environ, **json.loads(os.environ["SECRETS_JSON"])}
    else:
        env = os.environ
    lines = setup(cfg, env) if cmd == "setup" else check(cfg, env)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
