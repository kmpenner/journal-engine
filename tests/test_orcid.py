import pytest
from intake import orcid_checksum_ok, orcid_normalise


@pytest.mark.parametrize("iD", ["0000-0002-1825-0097", "0000-0001-5109-3700", "0000-0002-1694-233X"])
def test_valid_checksums(iD):
    assert orcid_checksum_ok(iD)


@pytest.mark.parametrize("iD", ["0000-0002-1825-0098", "0000-0002-1694-2330", "0000-0002-1825", "abc"])
def test_invalid_checksums(iD):
    assert not orcid_checksum_ok(iD)


def test_url_form_is_normalised():
    assert orcid_normalise("https://orcid.org/0000-0002-1825-0097") == "0000-0002-1825-0097"
    assert orcid_checksum_ok("https://orcid.org/0000-0002-1825-0097")
