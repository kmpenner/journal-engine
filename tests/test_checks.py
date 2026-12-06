"""Offline tests for checks.py. Nothing here touches the network; lookups are replaced by fakes."""
import checks


def test_nfc_flags_decomposed_text():
    decomposed = "é"  # e + combining acute, not NFC
    assert checks.nfc_problems("ok line\n" + decomposed + "\n") == [{"line": 2, "sample": decomposed}]
    assert checks.nfc_problems("é\n") == []


def test_scripture_problems_reported():
    assert checks.scripture_problems("See Obad 3 and Obad 21.") == []
    probs = checks.scripture_problems("See Obad 22.")
    assert probs and "21 verses" in probs[0]


def test_script_tokens_counts_hebrew_and_greek():
    res = checks.script_tokens("ברית and Αλφα")
    assert res["hebrew_tokens"] == 1 and res["greek_tokens"] == 1


def test_dois_extracted_without_trailing_punctuation():
    text = "See doi 10.1234/jdbs.2026.1. Also 10.5555/abc)."
    assert checks.dois(text) == ["10.1234/jdbs.2026.1", "10.5555/abc"]


def test_offline_run_does_not_call_lookup():
    def boom(doi):
        raise AssertionError("network used offline")
    res = checks.run_checks("10.1234/x", online=False, lookup=boom)
    assert res["online"] is False and res["dois"][0]["resolved"] is None
    assert res["problem_count"] == 0


def test_online_run_uses_injected_lookup_and_counts_failures():
    res = checks.run_checks("10.1000/a and 10.2000/b", online=True,
                            lookup=lambda d: "Title" if d == "10.1000/a" else None)
    assert [d["resolved"] for d in res["dois"]] == [True, False]
    assert res["problem_count"] == 1


def test_report_is_markdown_with_sections():
    res = checks.run_checks("Obad 22 and é")
    text = checks.render_report("2026-0001", res)
    assert text.startswith("# Integrity checks: 2026-0001")
    for heading in ["## Unicode normalization", "## Scripture references", "## Hebrew and Greek", "## DOIs"]:
        assert heading in text
    assert "not yet implemented" in text


def test_main_writes_report_and_exit_codes(tmp_path):
    src = tmp_path / "m.md"
    src.write_text("Clean text with Gen 1:1.\n", encoding="utf-8")
    out = tmp_path / "report.md"
    assert checks.main(["2026-0001", "--manuscript-file", str(src), "--out", str(out)]) == 0
    assert out.read_text().startswith("# Integrity checks")
    bad = tmp_path / "bad.md"
    bad.write_text("Jonah 4:12 is wrong.\n", encoding="utf-8")
    assert checks.main(["2026-0001", "--manuscript-file", str(bad), "--out", str(out)]) == 1
    assert checks.main(["2026-0001", "--manuscript-file", str(tmp_path / "missing.md")]) == 2
