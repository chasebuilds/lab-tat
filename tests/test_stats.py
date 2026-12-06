"""Percentile method: linear interpolation between closest ranks (R type 7)."""

import pytest

from lab_tat.stats import median, pct, percentile, summary

CASES = [
    ([5], 0, 5), ([5], 50, 5), ([5], 100, 5),
    ([1, 2], 0, 1), ([1, 2], 50, 1.5), ([1, 2], 100, 2), ([1, 2], 25, 1.25),
    ([1, 2, 3], 50, 2), ([1, 2, 3], 25, 1.5), ([1, 2, 3], 75, 2.5),
    ([1, 2, 3, 4], 50, 2.5), ([1, 2, 3, 4], 90, 3.7), ([1, 2, 3, 4], 95, 3.85),
    ([1, 2, 3, 4], 99, 3.97), ([1, 2, 3, 4], 100, 4),
    ([10, 20, 30, 40, 50], 50, 30), ([10, 20, 30, 40, 50], 90, 46),
    ([10, 20, 30, 40, 50], 95, 48), ([10, 20, 30, 40, 50], 10, 14),
    ([50, 10, 40, 20, 30], 50, 30), ([50, 10, 40, 20, 30], 90, 46),
    (list(range(1, 101)), 50, 50.5), (list(range(1, 101)), 90, 90.1),
    (list(range(1, 101)), 95, 95.05), (list(range(1, 101)), 99, 99.01),
    (list(range(1, 101)), 0, 1), (list(range(1, 101)), 100, 100),
    (list(range(0, 11)), 90, 9), (list(range(0, 11)), 95, 9.5), (list(range(0, 11)), 99, 9.9),
    ([0, 0, 0, 100], 50, 0), ([0, 0, 0, 100], 75, 25), ([0, 0, 0, 100], 99, 97),
    ([7, 7, 7], 90, 7), ([1.5, 2.5], 50, 2.0), ([-3, 3], 50, 0),
    ([2, 4, 4, 4, 5, 5, 7, 9], 50, 4.5), ([2, 4, 4, 4, 5, 5, 7, 9], 90, 7.6),
]


@pytest.mark.parametrize(("values", "p", "want"), CASES)
def test_percentile_exact(values, p, want):
    assert percentile(values, p) == pytest.approx(want, abs=1e-9)


@pytest.mark.parametrize(("values", "p", "want"), CASES)
def test_percentile_ignores_input_order(values, p, want):
    assert percentile(list(reversed(values)), p) == pytest.approx(want, abs=1e-9)


def test_percentile_does_not_mutate_input():
    xs = [3, 1, 2]
    percentile(xs, 50)
    assert xs == [3, 1, 2]


def test_percentile_empty_raises():
    with pytest.raises(ValueError, match="no values"):
        percentile([], 50)


@pytest.mark.parametrize("p", [-0.1, 100.1, -5, 101])
def test_percentile_out_of_range_raises(p):
    with pytest.raises(ValueError, match="outside"):
        percentile([1, 2, 3], p)


def test_percentile_is_monotone_in_p():
    xs = [4, 8, 15, 16, 23, 42]
    got = [percentile(xs, p) for p in range(0, 101, 5)]
    assert got == sorted(got)


def test_median_matches_percentile_50():
    assert median([1, 9, 5]) == 5 and median([1, 9, 5, 7]) == 6


def test_documented_method_in_module_docstring():
    import lab_tat.stats as s

    assert "linear interpolation" in s.__doc__ and "type 7" in s.__doc__
    assert "h = (n - 1) * p / 100" in s.__doc__


def test_matches_a_hand_worked_p90_of_ten():
    # n=10, h = 9 * 0.9 = 8.1, between the 9th and 10th values (index 8 and 9)
    xs = [12, 18, 25, 31, 40, 44, 52, 60, 75, 120]
    assert percentile(xs, 90) == pytest.approx(75 + 0.1 * (120 - 75))


def test_summary_rounds_to_one_decimal():
    s = summary([1, 2, 3, 4])
    assert s == {"median": 2.5, "p90": 3.7, "p95": 3.9}


def test_summary_empty_is_zeros():
    assert summary([]) == {"median": 0.0, "p90": 0.0, "p95": 0.0}


@pytest.mark.parametrize(("a", "b", "want"), [(1, 3, 33.3), (0, 5, 0.0), (5, 5, 100.0),
                                              (1, 8, 12.5), (2, 3, 66.7), (0, 0, 0.0)])
def test_pct(a, b, want):
    assert pct(a, b) == want
