from datetime import datetime

import pytest

from lab_tat.timeparse import ParseError, fmt, parse_timestamp

GOOD = [("2026-01-06T08:00", datetime(2026, 1, 6, 8, 0)),
        ("2026-01-06 08:00", datetime(2026, 1, 6, 8, 0)),
        ("2026-01-06T08:00:30", datetime(2026, 1, 6, 8, 0, 30)),
        ("  2026-12-31T23:59 ", datetime(2026, 12, 31, 23, 59)),
        ("2028-02-29T00:00", datetime(2028, 2, 29)),
        ("2026-01-01T00:00", datetime(2026, 1, 1))]
BAD = ["", "10:42", "2026-01-06", "2026-1-6T08:00", "2026-01-06T8:00", "2026-02-30T09:00",
       "2026-13-01T09:00", "2026-01-06T24:00", "2026-01-06T08:60", "2027-02-29T10:00",
       "not-a-time", "2026-01-06T08:00Z", "2026-01-06T08:00+00:00", "06/01/2026 08:00",
       "2026-01-06T08:00:61"]


@pytest.mark.parametrize(("text", "want"), GOOD)
def test_parses(text, want):
    assert parse_timestamp(text) == want


@pytest.mark.parametrize("text", BAD)
def test_rejects(text):
    with pytest.raises(ParseError):
        parse_timestamp(text)


def test_fmt_round_trip():
    t = datetime(2026, 3, 4, 5, 6)
    assert fmt(t) == "2026-03-04T05:06" and parse_timestamp(fmt(t)) == t


def test_parse_error_is_a_value_error():
    assert issubclass(ParseError, ValueError)
