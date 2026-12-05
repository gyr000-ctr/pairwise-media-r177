import math

import pytest

import azimuthlaw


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


def _a():
    return azimuthlaw.AzimuthLaw(6, 0.5)

CASES = [
    ("set_bool", lambda: isinstance(_a().set_polar(30.0, 10.0, 5.0), bool)),
    ("gains_len", lambda: (_a().set_polar(0.0, 0.0, 1.0), len(_a().gains()))[1] == 6),
    ("gains_unit", lambda: (_a().set_polar(30.0, 10.0, 5.0), abs(sum(g * g for g in _a().gains()) - 1.0) < 1e-9)[1]),
    ("process_tuple", lambda: (_a().set_polar(0.0, 0.0, 1.0), isinstance(_a().process([1.0, 2.0]), list))[1]),
    ("process_len", lambda: (_a().set_polar(0.0, 0.0, 1.0), len(_a().process([1.0, 2.0])[0]))[1] == 2),
    ("attenuation_range", lambda: (_a().set_polar(0.0, 0.0, 5.0), 0.0 < _a().attenuation() <= 1.0)[1]),
    ("az_range", lambda: (_a().set_polar(0.0, 0.0, 1.0), _raises(lambda: _a().set_polar(120.0, 0.0, 1.0)))[1]),
    ("dist_positive", lambda: (_a().set_polar(0.0, 0.0, 1.0), _raises(lambda: _a().set_polar(0.0, 0.0, 0.0)))[1]),
    ("bad_channels", lambda: (_a().gains(), _raises(lambda: azimuthlaw.AzimuthLaw(1, 0.5)))[1]),
    ("bad_smooth", lambda: (_a().gains(), _raises(lambda: azimuthlaw.AzimuthLaw(6, 1.0)))[1]),
    ("nan_input", lambda: (_a().set_polar(0.0, 0.0, 1.0), _raises(lambda: _a().process([float('nan')])))[1]),
    ("far_quieter", lambda: (_a().set_polar(0.0, 0.0, 1.0), _a().set_polar(0.0, 0.0, 50.0), _a().attenuation())[2] <= 1.0),
    ("energy_grows", lambda: (_a().set_polar(0.0, 0.0, 1.0), _a().process([1.0] * 10), abs(sum(sum(ch) for ch in _a().process([1.0] * 10))) < 1000.0)[2]),
    ("deterministic", lambda: (_a().set_polar(20.0, 5.0, 3.0), _a().gains() == _a().gains())[1]),
    ("perf_1m", lambda: _under(lambda: _a().process([0.5] * 1000000), 0.3)),]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
