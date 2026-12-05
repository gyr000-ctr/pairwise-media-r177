"""resampphase 契约测试（独立参照 + 题面边界 + 结构 + 性能）。

与 ``test_core.py`` 的冒烟用例不同，本文件自带一个**独立编写的暴力参照**
（直接按输出序号计算读取位置 ``p_j = j / ratio``，再对完整信号做两点
线性插值），不调用实现内部任何逻辑，用于验证：

* 输出值与独立参照一致（仅允许浮点误差）；
* 任意分块方式与一次性送入结果逐位一致（流式连续性、位置不回跳）；
* ratio 开区间校验、NaN 原子报错、空块、位置越界等边界行为；
* 实例只维护「小数读取位置 + 相邻两样本」三个插值标量，无历史缓存；
* 一百万样本分块 push 的耗时硬指标（<= 300ms）。
"""

import math
import random
import time
from collections import deque

import pytest

from resampphase import ResampPhase


# ---------------------------------------------------------------------------
# 独立暴力参照：不经过 ResampPhase，直接定义题面语义
# ---------------------------------------------------------------------------


def reference_resample(signal, ratio):
    """对完整信号按 ``p_j = j / ratio`` 做两点线性插值。

    返回在已到达样本范围内可确定的输出前缀：读取位置不超过最后一个样本
    下标 ``N-1``；恰好落在末样本时取端点值（等价于 frac=0 的左插值）。
    """
    n = len(signal)
    step = 1.0 / ratio
    out = []
    j = 0
    while True:
        p = j * step
        if p > n - 1 + 1e-12:
            break
        i = math.floor(p)
        frac = p - i
        if i >= n - 1:
            out.append(float(signal[n - 1]))
        else:
            out.append(float(signal[i] + (signal[i + 1] - signal[i]) * frac))
        j += 1
    return out


def _random_signal(n, seed, scale=2.0):
    rng = random.Random(seed)
    return [rng.uniform(-scale, scale) + 0.25 * math.sin(i / 4.0) for i in range(n)]


def _chunk(signal, bounds):
    return [signal[lo:hi] for lo, hi in bounds]


# ---------------------------------------------------------------------------
# 1. 构造参数 ratio：严格开区间 (0.01, 100)，正有限数
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [
    0.0, -0.0, -0.01, -1.0, -100.0,
    float("nan"), float("inf"), float("-inf"),
    0.01, 100.0,                 # 开区间端点本身必须拒绝
    0.009999999999, 100.0000000001,
    "0.5", None, 1 + 2j,
])
def test_bad_ratio_raises_value_error(bad):
    with pytest.raises(ValueError):
        ResampPhase(bad)


@pytest.mark.parametrize("good", [
    0.0100000001, 0.02, 0.5, 1.0, 2, 10.0, 99.999999999, 100.0 - 1e-12,
])
def test_good_ratio_constructs(good):
    r = ResampPhase(good)
    assert isinstance(r.position(), float)
    assert r.position() == 0.0
    assert r.consumed() == 0 and r.produced() == 0 and r.pending() == 0


def test_bool_ratio_semantics():
    # bool 是 int 子类：True 等价于 1.0（合法），False 等价于 0（越界）。
    assert isinstance(ResampPhase(True), ResampPhase)
    with pytest.raises(ValueError):
        ResampPhase(False)


# ---------------------------------------------------------------------------
# 2. 空块：返回 [] 且不改变任何状态
# ---------------------------------------------------------------------------


def test_empty_block_returns_empty_list_and_is_idempotent():
    r = ResampPhase(0.5)
    assert r.push([]) == []
    assert r.position() == 0.0
    assert r.consumed() == 0 and r.produced() == 0 and r.pending() == 0

    r.push([1.0, 2.0, 3.0, 4.0])
    snapshot = (r.position(), r.consumed(), r.produced(), r.pending())
    assert r.push([]) == []
    assert (r.position(), r.consumed(), r.produced(), r.pending()) == snapshot


# ---------------------------------------------------------------------------
# 3. NaN 样本：ValueError，且失败 push 是原子的（状态不前进）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_block", [
    [float("nan")],
    [1.0, float("nan")],
    [1.0, 2.0, float("nan")],
    [1.0, 2.0, 3.0, float("nan"), 5.0],
    [float("nan"), 1.0, 2.0],
])
def test_nan_sample_raises_and_leaves_state_untouched(bad_block):
    r = ResampPhase(0.5)
    r.push([1.0, 2.0, 3.0, 4.0])
    before = (r.position(), r.consumed(), r.produced(), r.pending())

    with pytest.raises(ValueError):
        r.push(bad_block)

    assert (r.position(), r.consumed(), r.produced(), r.pending()) == before

    # 失败后对象仍可继续流式处理，且与“从未收到坏块”的对照实例一致。
    follow = [10.0, 20.0, 30.0, 40.0]
    got = r.push(follow)
    control = ResampPhase(0.5)
    control.push([1.0, 2.0, 3.0, 4.0])
    assert got == control.push(follow)


def test_nan_on_fresh_instance_raises_value_error():
    with pytest.raises(ValueError):
        ResampPhase(1.0).push([0.0, float("nan"), 1.0])


# ---------------------------------------------------------------------------
# 4. 手算用例：线性插值在关键比例下的精确值
# ---------------------------------------------------------------------------


def test_hand_computed_half_ratio_ramp():
    # ratio=0.5：输出位置 0、2，分别取端点 s0=0、s2=2。
    assert ResampPhase(0.5).push([0.0, 1.0, 2.0, 3.0]) == [0.0, 2.0]


def test_hand_computed_identity_ratio_ramp():
    # ratio=1：位置 0..3，两点插值在整数位置恰好还原样本。
    assert ResampPhase(1.0).push([0.0, 1.0, 2.0, 3.0]) == [0.0, 1.0, 2.0, 3.0]


def test_hand_computed_upsample_ratio_two():
    # ratio=2：两个样本 [0,2] 在位置 0/0.5/1 上输出 0/1/2。
    assert ResampPhase(2.0).push([0.0, 2.0]) == [0.0, 1.0, 2.0]


def test_hand_computed_chunk_boundary_continuity():
    r = ResampPhase(0.5)
    first = r.push([0.0, 1.0])
    second = r.push([2.0, 3.0])
    assert first == [0.0]
    assert second == [2.0]
    assert first + second == ResampPhase(0.5).push([0.0, 1.0, 2.0, 3.0])


# ---------------------------------------------------------------------------
# 5. 与独立暴力参照逐值一致
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ratio", [
    0.0100001, 0.05, 0.1, 0.25, 0.3, 0.5, 0.9, 1.0,
    1.1, 1.5, 2.0, 3.0, 4.0, 10.0, 50.0, 99.999,
])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_outputs_match_independent_oracle(ratio, seed):
    signal = _random_signal(240, seed)
    got = ResampPhase(ratio).push(signal)
    expected = reference_resample(signal, ratio)

    # 边界处浮点判定可能让最后一个端点输出差 1 个；序列主体必须逐值吻合。
    assert abs(len(got) - len(expected)) <= 1, (ratio, len(got), len(expected))
    n_cmp = min(len(got), len(expected))
    max_err = max(abs(a - b) for a, b in zip(got[:n_cmp], expected[:n_cmp]))
    assert max_err < 1e-9, (ratio, seed, max_err)
    assert all(math.isfinite(v) for v in got)


def test_output_count_scales_with_ratio():
    signal = [0.5] * 1000
    for ratio in (0.25, 0.5, 1.0, 2.0, 4.0):
        r = ResampPhase(ratio)
        out = r.push(signal)
        # 输出/输入比应落在 ratio 的边界误差内（端点约定造成 O(1) 偏差）。
        assert abs(len(out) / len(signal) - ratio) < 0.02 * ratio + 0.02
        assert r.produced() == len(out)


# ---------------------------------------------------------------------------
# 6. 分块不变性：任意切分必须与一次性送入逐位一致（流式无回跳/无咔哒）
# ---------------------------------------------------------------------------


CHUNK_PATTERNS = [
    lambda n: [(i, i + 1) for i in range(n)],          # 单样本块
    lambda n: [(i, min(i + 7, n)) for i in range(0, n, 7)],
    lambda n: [(i, min(i + 64, n)) for i in range(0, n, 64)],
    lambda n: [(0, 1), (1, 3), (3, 10), (10, 100), (100, n)],
]


@pytest.mark.parametrize("ratio", [0.0100001, 0.1, 0.3, 0.5, 1.0, 1.7, 3.0, 10.0, 99.0])
@pytest.mark.parametrize("pattern_idx", range(len(CHUNK_PATTERNS)))
def test_chunking_is_bitwise_invariant(ratio, pattern_idx):
    signal = _random_signal(500, seed=100 + pattern_idx)
    one_shot = ResampPhase(ratio).push(list(signal))

    r = ResampPhase(ratio)
    streamed = []
    prev_pos = -1.0
    for lo, hi in CHUNK_PATTERNS[pattern_idx](len(signal)):
        out = r.push(signal[lo:hi])
        streamed.extend(out)
        pos = r.position()
        assert isinstance(pos, float)
        assert pos >= prev_pos  # 读取位置单调，绝不回跳
        prev_pos = pos

    assert streamed == one_shot
    assert r.produced() == len(streamed)
    assert r.consumed() + r.pending() == len(signal)
    assert r.pending() <= 2


def test_random_chunking_matches_one_shot():
    rng = random.Random(20261206)
    for ratio in (0.5, 1.0, 2.0, 0.37):
        signal = [rng.uniform(-3.0, 3.0) for _ in range(800)]
        one_shot = ResampPhase(ratio).push(list(signal))
        r = ResampPhase(ratio)
        streamed = []
        i = 0
        while i < len(signal):
            m = rng.randint(1, 50)
            streamed.extend(r.push(signal[i:i + m]))
            i += m
        assert streamed == one_shot


def test_deterministic_across_instances():
    block = _random_signal(64, seed=7)
    a = ResampPhase(0.5).push(list(block))
    b = ResampPhase(0.5).push(list(block))
    assert a == b


# ---------------------------------------------------------------------------
# 7. 计数与 pending 不变量
# ---------------------------------------------------------------------------


def test_counter_invariants_under_chunked_stream():
    rng = random.Random(5)
    r = ResampPhase(0.5)
    total = 0
    total_out = 0
    for _ in range(200):
        m = rng.randint(0, 37)
        block = [rng.uniform(-1, 1) for _ in range(m)]
        out = r.push(block)
        total += m
        total_out += len(out)
        assert r.produced() == total_out
        assert r.consumed() + r.pending() == total
        assert 0 <= r.pending() <= 2
        assert isinstance(r.consumed(), int)
        assert isinstance(r.produced(), int)
        assert isinstance(r.pending(), int)


def test_pending_bounded_by_two_after_large_push():
    r = ResampPhase(0.5)
    r.push([0.0] * 1000)
    assert r.pending() <= 2
    assert r.consumed() + r.pending() == 1000


# ---------------------------------------------------------------------------
# 8. 结构性要求：只有三个插值标量 + 计数，不缓存历史
# ---------------------------------------------------------------------------


def test_state_is_three_scalars_plus_counters_only():
    r = ResampPhase(0.5)
    r.push([1.0, 2.0, 3.0, 4.0, 5.0])
    # 三个规定的插值标量都存在且为标量
    assert isinstance(r._pos, float)
    assert isinstance(r._a, (int, float))
    assert isinstance(r._b, (int, float))
    # 实例状态中不得出现任何容器（历史缓存）
    container_types = (list, tuple, dict, set, frozenset, deque)
    for name, value in r.__dict__.items():
        assert not isinstance(value, container_types), name


def test_no_history_growth_with_long_stream():
    r = ResampPhase(0.5)
    for _ in range(100):
        r.push([0.5] * 1000)
    state_size = len(r.__dict__)
    assert state_size <= 8  # ratio/step + 三插值标量 + 三计数
    assert r.pending() <= 2


# ---------------------------------------------------------------------------
# 9. 硬性能：一百万个输入样本（1000 个 1000 样本分块）<= 300ms
# ---------------------------------------------------------------------------


def test_perf_1m_samples_in_1000_chunks_under_300ms():
    t0 = time.perf_counter()
    results = [ResampPhase(0.5).push([0.5] * 1000) for _ in range(1000)]
    elapsed = time.perf_counter() - t0
    assert sum(len(x) for x in results) == 500_000
    assert elapsed <= 0.3, f"1M samples took {elapsed*1000:.1f}ms"


def test_perf_single_instance_chunked_1m_under_300ms():
    r = ResampPhase(0.5)
    t0 = time.perf_counter()
    produced = 0
    for _ in range(1000):
        produced += len(r.push([0.5] * 1000))
    elapsed = time.perf_counter() - t0
    assert produced == 500_000
    assert elapsed <= 0.3, f"streaming 1M took {elapsed*1000:.1f}ms"
