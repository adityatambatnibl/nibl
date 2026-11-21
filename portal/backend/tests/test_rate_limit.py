"""Run: venv\\Scripts\\python.exe -m pytest tests  (or: python tests\\test_rate_limit.py)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.core.rate_limit import RateLimiter, minutes


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


def test_blocks_after_limit_and_frees_after_window():
    c = Clock(); r = RateLimiter(3, 60, clock=c)
    for _ in range(3):
        assert r.blocked_for("A@nibl.in") == 0
        r.hit("a@nibl.in ")                      # case / spaces do not matter
    assert 1 <= r.blocked_for("a@nibl.in") <= 61
    assert r.blocked_for("b@nibl.in") == 0       # other people are not affected
    c.t += 61
    assert r.blocked_for("a@nibl.in") == 0


def test_reset_clears():
    r = RateLimiter(1, 60, clock=Clock())
    r.hit("x"); assert r.blocked_for("x")
    r.reset("X"); assert r.blocked_for("x") == 0


def test_minutes():
    assert minutes(1) == 1 and minutes(60) == 1 and minutes(61) == 2


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f(); print("OK", n)
