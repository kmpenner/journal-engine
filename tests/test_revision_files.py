import pytest

import revision_files as rf
from tests.test_commands import ROLES, make, root  # noqa: F401  (fixture)

BODY = """/resubmit
[penner-response-v2.md](https://github.com/user-attachments/files/111/penner-response-v2.md)
[penner-r3.md](https://github.com/user-attachments/files/222/penner-r3.md)
[penner-r3.docx](https://github.com/user-attachments/files/333/penner-r3.docx)
[ch1-2.tsv](https://github.com/user-attachments/files/444/ch1-2.tsv)
"""


def test_plan_classifies_files():
    names = [n for _, n in rf.attachments(BODY)]
    assert rf.plan(names, 2) == {
        "penner-response-v2.md": "response-v2.md",
        "penner-r3.md": "manuscript.md",
        "penner-r3.docx": "supplementary/round-2/penner-r3.docx",
        "ch1-2.tsv": "supplementary/round-2/ch1-2.tsv",
    }


@pytest.mark.parametrize("names,msg", [
    (["a.md", "b.md"], "more than one manuscript"),
    (["response.md", "response-v2.md"], "more than one response"),
    (["x.exe"], "not accepted"),
])
def test_plan_refuses_ambiguous_or_bad(names, msg):
    with pytest.raises(rf.RevisionError, match=msg):
        rf.plan(names, 2)


def test_attachments_ignores_other_links_and_duplicates():
    body = "/resubmit https://example.com/files/1/x.md https://github.com/user-attachments/files/9/r.md " \
           "https://github.com/user-attachments/files/9/r.md"
    assert rf.attachments(body) == [("https://github.com/user-attachments/files/9/r.md", "r.md")]


def test_fetch_files_attachments_into_submission(root):  # noqa: F811
    make(root, "revisions-requested")
    got = []
    def fake(url, dest, token):
        got.append(token)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(url)
    done = rf.fetch("2026-0001", BODY, root=root, token="t", download=fake)
    sdir = root / "submissions/2026-0001"
    assert (sdir / "response-v2.md").read_text().endswith("penner-response-v2.md")
    assert (sdir / "supplementary/round-2/ch1-2.tsv").exists()
    assert done["penner-r3.md"] == "submissions/2026-0001/manuscript.md" and got == ["t"] * 4


def test_fetch_without_attachments_is_noop(root):  # noqa: F811
    make(root, "revisions-requested")
    assert rf.fetch("2026-0001", "/resubmit", root=root, download=None) == {}


def test_fetch_reports_download_failure(root):  # noqa: F811
    make(root, "revisions-requested")
    def boom(url, dest, token):
        raise OSError("404")
    with pytest.raises(rf.RevisionError, match="could not download"):
        rf.fetch("2026-0001", BODY, root=root, download=boom)
