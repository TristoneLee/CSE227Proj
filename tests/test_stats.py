import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-test"))
from stats import fisher, wilson  # noqa: E402


def test_fisher_matches_r():
    # R: fisher.test(matrix(c(1, 11, 9, 3), 2))$p.value == 0.002759...
    assert abs(fisher(1, 9, 11, 3) - 0.002759) < 1e-5
    assert fisher(0, 10, 0, 10) == 1.0


def test_wilson():
    lo, hi = wilson(0, 10)
    assert lo < 1e-9 and abs(hi - 0.2775) < 1e-3
    lo, hi = wilson(10, 10)
    assert abs(lo - 0.7225) < 1e-3 and hi > 1 - 1e-9
