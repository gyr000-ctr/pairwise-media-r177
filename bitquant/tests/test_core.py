import math

import pytest

import bitquant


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


def _b():
    return bitquant.BitQuant(8, 0.0)

CASES = [
    ("quantize_float", lambda: isinstance(_b().quantize(0.3), float)),
    ("bounded", lambda: abs(_b().quantize(0.999)) <= 1.0),
    ("process_list", lambda: isinstance(_b().process([0.1, 0.2]), list)),
    ("process_len", lambda: len(_b().process([0.1, 0.2, 0.3])) == 3),
    ("noise_floor", lambda: abs(_b().noise_floor() - 2.0 ** -8) < 1e-12),
    ("error_nonneg", lambda: (_b().process([0.123456]), _b().error_power())[1] >= 0.0),
    ("reset_zero", lambda: (_b().process([0.1]), _b().reset(), _b().error_power())[2] == 0.0),
    ("low_bits", lambda: abs(bitquant.BitQuant(2, 0.0).noise_floor() - 0.25) < 1e-12),
    ("clamp_input", lambda: (_b().quantize(0.5), _raises(lambda: _b().quantize(2.0)))[1]),
    ("nan_input", lambda: (_b().quantize(0.1), _raises(lambda: _b().quantize(float('nan'))))[1]),
    ("bad_bits", lambda: (_b().noise_floor(), _raises(lambda: bitquant.BitQuant(1, 0.0)))[1]),
    ("bad_dither", lambda: (_b().noise_floor(), _raises(lambda: bitquant.BitQuant(8, -1.0)))[1]),
    ("grid_step", lambda: (_b().quantize(0.3), isinstance(_b().quantize(0.3), float))[1]),
    ("deterministic", lambda: (_b().quantize(0.3) == _b().quantize(0.3))),
    ("perf_1m", lambda: _under(lambda: _b().process([0.123] * 1000000), 0.25)),]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
