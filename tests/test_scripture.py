import scripture


def test_chapter_counts_cover_the_canon():
    assert len(scripture.BOOKS) == 66
    assert scripture.BOOK_BY_NAME["Psalms"]["chapters"] == 150
    assert scripture.BOOK_BY_NAME["Revelation"]["chapters"] == 22


def test_find_refs_parses_abbreviations_and_ranges():
    refs = scripture.find_refs("See Obad 3, 1 Sam 2:4, and Gen 1:1–3 (Matt 5:3-12).")
    assert [(r["book"], r["chapter"], r["verse"], r["end_verse"]) for r in refs] == [
        ("Obadiah", 3, None, None), ("1 Samuel", 2, 4, None), ("Genesis", 1, 1, 3), ("Matthew", 5, 3, 12)]


def test_books_in_is_distinct_and_ordered():
    assert scripture.books_in("Obad 1; Obad 2; Ps 151") == ["obadiah", "psalms"]


def test_validate_flags_impossible_references():
    ok = scripture.find_refs("Obad 21")[0]
    assert scripture.validate_ref(ok) == []  # verse 21 exists in Obadiah
    bad = scripture.find_refs("Obad 22")[0]
    assert scripture.validate_ref(bad)
    assert scripture.validate_ref(scripture.find_refs("Gen 51:1")[0])  # 50 chapters
    assert scripture.validate_ref(scripture.find_refs("Jonah 4:11")[0]) == []
    assert scripture.validate_ref(scripture.find_refs("Jonah 4:12")[0])


def test_fold_removes_niqqud_and_greek_accents():
    assert scripture.fold("בְּרֵאשִׁית") == scripture.fold("בראשית")
    assert scripture.fold("Ἰησοῦς") == "ιησους"
    assert scripture.fold("ברית") == "ברית"
