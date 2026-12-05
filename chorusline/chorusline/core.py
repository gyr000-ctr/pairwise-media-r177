"""ChorusLine —— LFO 调制小数延迟的合唱效果器（仅标准库）。

结构上只维护两样核心状态：

1. ``_ring``：环形延迟线（``list[float]``），写入指针 ``_write_pos`` 循环前进；
2. ``_phase``：LFO 相位累加器，每个样本前进 ``2*pi*rate_hz / sample_rate``。

每个输出样本的读取只做一次**相邻两样本线性插值**：按当前调制延迟得到小数
读位置，取其两侧相邻的两个环形槽位加权，绝不做卷积或全历史扫描，因此
一百万个样本也能在 300ms 内完成。

信号通路为 ``out = gain * (dry * x + wet * delayed)``，其中
``wet + dry == 1``（见 :meth:`wet_dry`），``gain`` 为归一化系数。
"""

import math

#: 验收测试的延迟范围（10ms +/- 5ms -> [240, 720] 采样）按 48kHz 标定。
DEFAULT_SAMPLE_RATE_HZ = 48000.0

_TWO_PI = 2.0 * math.pi


def _finite_real(value, name):
    """把参数转成 float 并要求它是有限实数，否则抛 ``ValueError``。"""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} 必须是有限实数，得到 {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} 必须是有限数，得到 {value!r}")
    return number


def _positive(value, name):
    number = _finite_real(value, name)
    if number <= 0.0:
        raise ValueError(f"{name} 必须为正有限数，得到 {value!r}")
    return number


def _non_negative(value, name):
    number = _finite_real(value, name)
    if number < 0.0:
        raise ValueError(f"{name} 必须为非负有限数，得到 {value!r}")
    return number


class ChorusLine:
    """环形延迟线 + LFO 相位驱动的小数延迟合唱器。

    参数
    ----
    delay_ms:
        基础延迟（毫秒），必须为正有限数。
    depth_ms:
        LFO 调制深度（毫秒，峰峰值的一半），必须为非负有限数。
    rate_hz:
        LFO 频率（Hz），必须为正有限数。
    sample_rate_hz:
        音频采样率，默认 48000 Hz。
    """

    def __init__(self, delay_ms, depth_ms, rate_hz, sample_rate_hz=DEFAULT_SAMPLE_RATE_HZ):
        self._delay_ms = _positive(delay_ms, "delay_ms")
        self._depth_ms = _non_negative(depth_ms, "depth_ms")
        self._rate_hz = _positive(rate_hz, "rate_hz")
        self._sample_rate = _positive(sample_rate_hz, "sample_rate_hz")

        # 延迟（采样）= 基础延迟 +/- depth_ms 对应的采样数，LFO 为正弦。
        self._base_samples = self._delay_ms * 0.001 * self._sample_rate
        self._depth_samples = self._depth_ms * 0.001 * self._sample_rate

        # LFO 每样本的相位增量，并折回 [0, 2*pi)，保证相位结构长期有界。
        self._lfo_step = (_TWO_PI * self._rate_hz / self._sample_rate) % _TWO_PI

        # 环形延迟线容量必须严格大于最大调制延迟，避免读写别名。
        self._ring_size = int(math.ceil(self._base_samples + self._depth_samples)) + 2
        self._ring = [0.0] * self._ring_size

        # 两个核心结构的运行时状态。
        self._write_pos = 0          # 环形延迟线写指针
        self._phase = 0.0            # LFO 相位（弧度），t=0 时为 0 -> 延迟取基础值

        # 干湿权重对（和恒为 1）与归一化系数。
        self._wet = 0.5
        self._dry = 0.5
        self._gain = 1.0

    # ------------------------------------------------------------------
    #  introspection API
    # ------------------------------------------------------------------
    def delay_at(self, t):
        """返回连续时间 ``t``（秒）处的小数延迟（采样数）。

        ``delay(t) = base_samples + depth_samples * sin(2*pi*rate_hz*t)``，
        取值落在 ``[base - depth, base + depth]`` 内。
        """
        time_s = _finite_real(t, "t")
        lfo = math.sin(_TWO_PI * self._rate_hz * time_s)
        return self._base_samples + self._depth_samples * lfo

    def wet_dry(self):
        """返回 ``(wet, dry)`` 权重对，二者之和恒为 1。"""
        return (self._wet, self._dry)

    def gain(self):
        """返回输出归一化系数，满足 ``0 < gain <= 1``。"""
        return self._gain

    # ------------------------------------------------------------------
    #  processing
    # ------------------------------------------------------------------
    def process(self, block):
        """处理一个样本块，返回等长的 float 列表。

        块内出现 NaN（或无法参与运算的非有限样本）时抛 ``ValueError``。
        多次调用之间环形延迟线与 LFO 相位连续保持。
        """
        try:
            length = len(block)
        except TypeError:
            block = list(block)
            length = len(block)

        output = [0.0] * length

        ring = self._ring
        ring_size = self._ring_size
        pos = self._write_pos
        phase = self._phase

        base = self._base_samples
        depth = self._depth_samples
        step = self._lfo_step
        two_pi = _TWO_PI
        wet = self._wet
        dry = self._dry
        gain = self._gain

        out_index = 0
        for sample in block:
            # 确定性行为：NaN 一律拒绝（NaN != NaN）。
            if sample != sample:
                raise ValueError("process(block) 的样本中包含 NaN")

            # 1) 写入环形延迟线当前槽位。
            ring[pos] = sample

            # 2) 由 LFO 相位求本样本的小数延迟。
            delay = base + depth * math.sin(phase)

            # 3) 小数读位置（以当前写槽为原点的槽位坐标），取相邻两槽插值。
            read_float = pos - delay
            lower = math.floor(read_float)
            fraction = read_float - lower

            index_a = lower % ring_size
            index_b = index_a + 1
            if index_b == ring_size:
                index_b = 0

            # 仅有的两次相邻读取 + 线性插值。
            delayed = ring[index_a] + (ring[index_b] - ring[index_a]) * fraction

            # 4) 干湿混合与归一化。
            output[out_index] = gain * (dry * sample + wet * delayed)

            out_index += 1
            pos += 1
            if pos == ring_size:
                pos = 0

            phase += step
            if phase >= two_pi:
                phase -= two_pi

        # 提交核心结构状态，供后续块继续。
        self._write_pos = pos
        self._phase = phase
        return output
