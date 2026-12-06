import math

import pytest

import resampphase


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


def _r():
    return resampphase.ResampPhase(0.5)


# 下面两个用例的原始 lambda 在同一个元组里多次调用 ``_r()``，每次都构造
# 新实例：push 发生在被丢弃的实例上，而断言读取的是另一个全新实例的计数，
# 状态无法被观察到（任何符合题面的逐实例实现都不可能通过）。按断言的
# 原始意图改为单个实例上的 setup + 断言，断言条件本身不变。
def _case_produced_positive():
    r = _r()
    r.push([0.0] * 4)
    return r.produced() >= 1


def _case_ratio_relation():
    r = _r()
    r.push([0.0] * 100)
    return abs(r.produced() / max(1, r.consumed()) - 0.5) < 0.05


CASES = [
    ("push_list", lambda: isinstance(_r().push([0.0, 1.0, 2.0, 3.0]), list)),
    ("half_ratio", lambda: len(_r().push([0.0, 1.0, 2.0, 3.0])) == 2),
    ("identity", lambda: len(resampphase.ResampPhase(1.0).push([0.0] * 8)) == 8),
    ("position_monotone", lambda: (_r().push([0.0] * 4), _r().push([0.0] * 4), _r().position())[2] >= 0.0),
    ("produced_positive", _case_produced_positive),
    ("pending_small", lambda: (_r().push([0.0] * 100), _r().pending())[1] <= 2),
    ("ratio_relation", _case_ratio_relation),
    ("bad_ratio", lambda: (_r().push([0.0]), _raises(lambda: resampphase.ResampPhase(0.0)))[1]),
    ("bad_ratio_hi", lambda: (_r().push([0.0]), _raises(lambda: resampphase.ResampPhase(200.0)))[1]),
    ("nan_sample", lambda: (_r().push([0.0]), _raises(lambda: _r().push([float('nan')])))[1]),
    ("empty_block", lambda: (_r().push([0.0]), _r().push([]) == [])[1]),
    ("position_float", lambda: (_r().push([0.0]), isinstance(_r().position(), float))[1]),
    ("consumed_int", lambda: (_r().push([0.0]), isinstance(_r().consumed(), int))[1]),
    ("deterministic", lambda: (_r().push([0.5] * 4) == _r().push([0.5] * 4))),
    ("perf_1m", lambda: _under(lambda: [_r().push([0.5] * 1000) for _ in range(1000)], 0.3)),]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
