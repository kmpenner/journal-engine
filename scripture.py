"""Scripture references and Unicode folding shared by build.py (search, passages) and checks.py (M6).

Versification: the Protestant canon in English / Masoretic numbering. Chapter counts are complete.
Verse counts are bundled only for the books listed in VERSE_COUNTS; other chapters are not verse-checked.
TODO: LXX (Rahlfs-Hanhart) and NA28 tables; Psalm 151 and Greek-only additions.
"""
import re
import unicodedata

# (name, slug, SBL abbreviations, chapter verse counts or None when unknown)
BOOKS = [
    ("Genesis", ["Gen"], 50), ("Exodus", ["Exod", "Ex"], 40), ("Leviticus", ["Lev"], 27),
    ("Numbers", ["Num"], 36), ("Deuteronomy", ["Deut"], 34), ("Joshua", ["Josh"], 24),
    ("Judges", ["Judg"], 21), ("Ruth", ["Ruth"], 4), ("1 Samuel", ["1 Sam"], 31),
    ("2 Samuel", ["2 Sam"], 24), ("1 Kings", ["1 Kgs"], 22), ("2 Kings", ["2 Kgs"], 25),
    ("1 Chronicles", ["1 Chr"], 29), ("2 Chronicles", ["2 Chr"], 36), ("Ezra", ["Ezra"], 10),
    ("Nehemiah", ["Neh"], 13), ("Esther", ["Esth"], 10), ("Job", ["Job"], 42), ("Psalms", ["Ps", "Pss"], 150),
    ("Proverbs", ["Prov"], 31), ("Ecclesiastes", ["Eccl", "Qoh"], 12), ("Song of Songs", ["Song"], 8),
    ("Isaiah", ["Isa"], 66), ("Jeremiah", ["Jer"], 52), ("Lamentations", ["Lam"], 5),
    ("Ezekiel", ["Ezek"], 48), ("Daniel", ["Dan"], 12), ("Hosea", ["Hos"], 14), ("Joel", ["Joel"], 3),
    ("Amos", ["Amos"], 9), ("Obadiah", ["Obad"], 1), ("Jonah", ["Jonah"], 4), ("Micah", ["Mic"], 7),
    ("Nahum", ["Nah"], 3), ("Habakkuk", ["Hab"], 3), ("Zephaniah", ["Zeph"], 3), ("Haggai", ["Hag"], 2),
    ("Zechariah", ["Zech"], 14), ("Malachi", ["Mal"], 4),
    ("Matthew", ["Matt"], 28), ("Mark", ["Mark"], 16), ("Luke", ["Luke"], 24), ("John", ["John"], 21),
    ("Acts", ["Acts"], 28), ("Romans", ["Rom"], 16), ("1 Corinthians", ["1 Cor"], 16),
    ("2 Corinthians", ["2 Cor"], 13), ("Galatians", ["Gal"], 6), ("Ephesians", ["Eph"], 6),
    ("Philippians", ["Phil"], 4), ("Colossians", ["Col"], 4), ("1 Thessalonians", ["1 Thess"], 5),
    ("2 Thessalonians", ["2 Thess"], 3), ("1 Timothy", ["1 Tim"], 6), ("2 Timothy", ["2 Tim"], 4),
    ("Titus", ["Titus"], 3), ("Philemon", ["Phlm"], 1), ("Hebrews", ["Heb"], 13), ("James", ["Jas"], 5),
    ("1 Peter", ["1 Pet"], 5), ("2 Peter", ["2 Pet"], 3), ("1 John", ["1 John"], 5), ("2 John", ["2 John"], 1),
    ("3 John", ["3 John"], 1), ("Jude", ["Jude"], 1), ("Revelation", ["Rev"], 22),
]

# Verse counts per chapter, where bundled (English/MT numbering). Keys are the book name.
VERSE_COUNTS = {
    "Obadiah": [21],
    "Jonah": [17, 10, 10, 11],
    "Haggai": [15, 23],
    "Philemon": [25],
    "2 John": [13],
    "3 John": [15],
    "Jude": [25],
}

BOOK_BY_NAME = {name: {"name": name, "slug": name.lower().replace(" ", "-"),
                       "chapters": ch} for name, _abbr, ch in BOOKS}
ABBR_TO_NAME = {a: name for name, abbrs, _ in BOOKS for a in abbrs}
ABBR_TO_NAME.update({name: name for name, _, _ in BOOKS})
_ALT = "|".join(re.escape(a) for a in sorted(ABBR_TO_NAME, key=len, reverse=True))
# "Obad 3", "Ps 151:1", "Gen 1:1-3", "1 Sam 2:4" (only a book in the table, then a chapter number)
REF_RE = re.compile(rf"(?<!\w)(?<!\d )({_ALT})\.?\s*(\d{{1,3}})(?::(\d{{1,3}})(?:[–-](\d{{1,3}}))?)?(?![\w])")


def slug_of(name):
    return name.lower().replace(" ", "-")


def find_refs(text):
    """Return a list of dicts {book, slug, chapter, verse, end_verse, raw} in order of appearance."""
    out = []
    for m in REF_RE.finditer(text):
        name = ABBR_TO_NAME[m.group(1)]
        out.append({"book": name, "slug": slug_of(name), "chapter": int(m.group(2)),
                    "verse": int(m.group(3)) if m.group(3) else None,
                    "end_verse": int(m.group(4)) if m.group(4) else None, "raw": m.group(0)})
    return out


def books_in(text):
    """Distinct book slugs referred to in a text, for the build-time scripture_refs field (SPEC §8.3)."""
    seen = []
    for r in find_refs(text):
        if r["slug"] not in seen:
            seen.append(r["slug"])
    return seen


def validate_ref(ref):
    """Return a list of problems with one parsed reference (empty when it exists in the table)."""
    book = BOOK_BY_NAME[ref["book"]]
    chapters = book["chapters"]
    problems = []
    single = chapters == 1
    chapter, verse = ref["chapter"], ref["verse"]
    if single and verse is None:
        # "Obad 3" means verse 3 of the only chapter.
        verse, chapter = chapter, 1
    if chapter < 1 or chapter > chapters:
        return [f"{ref['raw']}: {ref['book']} has {chapters} chapter(s)"]
    counts = VERSE_COUNTS.get(ref["book"])
    if verse is None or counts is None:
        return problems
    max_v = counts[chapter - 1]
    if verse < 1 or verse > max_v:
        problems.append(f"{ref['raw']}: chapter {chapter} has {max_v} verses")
    if ref["end_verse"] is not None and (ref["end_verse"] < verse or ref["end_verse"] > max_v):
        problems.append(f"{ref['raw']}: range end {ref['end_verse']} is outside chapter {chapter}")
    return problems


# ---------------------------------------------------------------- Unicode folding (SPEC §8.3)

def fold(text):
    """Diacritic-folded, lowercase form for search. Hebrew cantillation and niqqud and Greek accents
    are removed (Mn category plus U+0591-U+05C7). Mirrored in templates/search.html."""
    text = unicodedata.normalize("NFD", text)
    out = []
    for ch in text:
        if "֑" <= ch <= "ׇ":
            continue
        if unicodedata.category(ch).startswith("M"):
            continue
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out)).lower()
