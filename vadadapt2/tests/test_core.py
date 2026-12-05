import math

import pytest

import vadadapt2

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


def _v():
    return vadadapt2.VadAdapt2(2, 2, 0.02, 0.3)

CASES = [
    ('push_str', lambda: isinstance(_v().push(0.9), str)),
    ('initial_state', lambda: _v().state() == 'silence'),
    ('attack_state', lambda: (_v().push(0.9), _v().push(0.9), _v().state())[2] == 'active'),
    ('peak_tracks', lambda: (_v().push(0.9), _v().push(0.9), _v().segment_peak())[2] >= 0.9),
    ('hold_on_drop', lambda: (_v().push(0.9), _v().push(0.9), _v().push(0.1), _v().state())[3] != 'silence'),
    ('ends_after_hold', lambda: ([_v().push(0.9), _v().push(0.9), _v().push(0.1), _v().push(0.1), _v().push(0.1)], _v().state())[1] == 'silence'),
    ('threshold_floor', lambda: (_v().push(0.0), _v().threshold() >= 0.02)[1]),
    ('segments_list', lambda: (_v().push(0.9), _v().push(0.9), isinstance(_v().segments(), list))[2]),
    ('score_range', lambda: (_v().push(0.5), _raises(lambda: _v().push(1.5)))[1]),
    ('nan_score', lambda: (_v().push(0.5), _raises(lambda: _v().push(float('nan'))))[1]),
    ('bad_attack', lambda: (_v().push(0.5), _raises(lambda: vadadapt2.VadAdapt2(0, 2, 0.02, 0.3)))[1]),
    ('bad_floor', lambda: (_v().push(0.5), _raises(lambda: vadadapt2.VadAdapt2(2, 2, 0.0, 0.3)))[1]),
    ('bad_drop', lambda: (_v().push(0.5), _raises(lambda: vadadapt2.VadAdapt2(2, 2, 0.02, 1.5)))[1]),
    ('deterministic', lambda: (_v().push(0.9) == _v().push(0.9))),
    ('perf_500k', lambda: _under(lambda: [_v().push(0.6 if i % 3 else 0.05) for i in range(500000)], 0.3)),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
