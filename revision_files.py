"""Pick up a revision attached to a `/resubmit` comment (SPEC §6.1).

External authors cannot push to the private repository, so they attach their files to the
`/resubmit` comment. This module finds GitHub attachment links in the comment, downloads them
(authenticated, size-capped, https only) and files them under submissions/<id>/:

- a `.md` whose name contains "response"  -> response-v<n>.md (n = the round being started)
- exactly one other `.md`                  -> manuscript.md
- other allowed files (.docx, data, code)  -> supplementary/round-<n>/<name>

Downloads are treated as data only; nothing downloaded is executed. Role and state checks stay
in commands.py: the workflow commits only if the command is then accepted.

Usage: python revision_files.py --id SID --body-file FILE   (prints JSON; exit 1 on error)
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from records import ROOT, load_meta, submission_dir

URL_RE = re.compile(r"https://github\.com/user-attachments/files/\d+/([A-Za-z0-9._-]+)")
SUPP_EXT = {".docx", ".odt", ".pdf", ".tsv", ".csv", ".txt", ".json", ".yml", ".yaml", ".xml",
            ".zip", ".py", ".r", ".ipynb", ".bib"}
MAX_BYTES = 20 * 1024 * 1024


class RevisionError(Exception):
    pass


def attachments(body):
    """[(url, filename)] for each distinct attachment link in the comment, in order."""
    seen, out = set(), []
    for m in URL_RE.finditer(body or ""):
        if m.group(0) not in seen:
            seen.add(m.group(0))
            out.append((m.group(0), m.group(1)))
    return out


def plan(names, new_round):
    """Map attachment filenames to repo paths relative to the submission dir."""
    resp = [n for n in names if n.lower().endswith(".md") and "response" in n.lower()]
    mss = [n for n in names if n.lower().endswith(".md") and n not in resp]
    other = [n for n in names if not n.lower().endswith(".md")]
    if len(resp) > 1:
        raise RevisionError(f"more than one response file attached: {', '.join(resp)}")
    if len(mss) > 1:
        raise RevisionError(f"more than one manuscript .md attached: {', '.join(mss)}; attach only one")
    bad = [n for n in other if Path(n).suffix.lower() not in SUPP_EXT]
    if bad:
        raise RevisionError(f"file type not accepted: {', '.join(bad)}")
    out = {}
    if resp:
        out[resp[0]] = f"response-v{new_round}.md"
    if mss:
        out[mss[0]] = "manuscript.md"
    for n in other:
        out[n] = f"supplementary/round-{new_round}/{n}"
    return out


def _download(url, dest, token):
    req = urllib.request.Request(url, headers={"Authorization": f"token {token}"} if token else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        if not r.geturl().startswith("https://"):
            raise RevisionError(f"refusing non-https redirect for {url}")
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise RevisionError(f"{dest.name} is larger than {MAX_BYTES // 2**20} MB")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def fetch(sid, body, root=ROOT, token=None, download=_download):
    """Download and file the attachments. Returns {filename: repo path}; {} if none attached."""
    meta = load_meta(sid, root)
    found = attachments(body)
    if not found:
        return {}
    mapping = plan([n for _, n in found], meta.get("round", 1) + 1)
    sdir = submission_dir(sid, root)
    done = {}
    for url, name in found:
        dest = sdir / mapping[name]
        try:
            download(url, dest, token)
        except RevisionError:
            raise
        except Exception as e:  # noqa: BLE001 - report any network failure plainly
            hint = (" (the workflow's token cannot read attachments; the editor must set the"
                " ATTACHMENTS_TOKEN secret)") if "404" in str(e) else ""
            raise RevisionError(f"could not download {name} ({e}){hint}; attach it again or ask the editor") from e
        done[name] = str(dest.relative_to(root))
    return done


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--body-file", required=True)
    a = ap.parse_args(argv)
    try:
        done = fetch(a.id, Path(a.body_file).read_text(), token=os.environ.get("GH_TOKEN"))
    except RevisionError as e:
        print(json.dumps({"ok": False, "message": str(e)}))
        return 1
    print(json.dumps({"ok": True, "files": done}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
