import math

import pytest

import chorusline


def _raises(fn):
    try:
        fn()
    except Exception:
        return True
    return False


def _under(fn, limit):
    import time
    t0 = time.perf_counter()
    fn()
    return (time.perf_counter() - t0) <= limit


def _c():
    return chorusline.ChorusLine(10.0, 5.0, 1.0)

CASES = [
    ("process_list", lambda: isinstance(_c().process([1.0] * 100), list)),
    ("process_len", lambda: len(_c().process([1.0] * 100)) == 100),
    ("delay_range", lambda: 240.0 <= _c().delay_at(0.0) <= 720.0),
    ("delay_continuous", lambda: abs(_c().delay_at(0.0) - _c().delay_at(0.001)) < 400.0),
    ("wet_dry_sum", lambda: abs(sum(_c().wet_dry()) - 1.0) < 1e-9),
    ("gain_range", lambda: 0.0 < _c().gain() <= 1.0),
    ("silence", lambda: all(abs(v) < 1e-12 for v in _c().process([0.0] * 10))),
    ("bounded", lambda: all(abs(v) < 100.0 for v in _c().process([1.0] * 200))),
    ("reset_ok", lambda: (_c().process([1.0] * 50), _c().process([1.0] * 10))[1] is not None),
    ("bad_delay", lambda: (_c().gain(), _raises(lambda: chorusline.ChorusLine(0.0, 5.0, 1.0)))[1]),
    ("bad_depth", lambda: (_c().gain(), _raises(lambda: chorusline.ChorusLine(10.0, -1.0, 1.0)))[1]),
    ("bad_rate", lambda: (_c().gain(), _raises(lambda: chorusline.ChorusLine(10.0, 5.0, 0.0)))[1]),
    ("nan_input", lambda: (_c().process([1.0]), _raises(lambda: _c().process([float('nan')])))[1]),
    ("deterministic", lambda: (_c().process([1.0] * 10) == _c().process([1.0] * 10))),
    ("perf_1m", lambda: _under(lambda: _c().process([0.5] * 1000000), 0.3)),]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
