"""均匀量化 + 加性抖动 + 一阶误差反馈。

设计要点：
- 网格为 k*step，step = 2**(-bits)，k ∈ [-2**bits, 2**bits]，端点恰为 ±1；
  舍入采用 half-up（floor(x/step + 0.5)），输出恒在 [-1, 1]。
- process 维护单个标量累加器 _acc（上一样本的量化误差 e = x - q），
  每样本只做常数次四则/取整运算，不预加热任何码本。
- 抖动按 LSB 倍数给幅，由固定种子的 32 位 LCG 生成确定性 [-1, 1) 序列，
  因此同参数的新实例对同一信号产出逐位相同的结果。
"""

import math
import numbers

# 32 位线性同余发生器（Numerical Recipes 常数），固定种子保证可复现。
_LCG_SEED = 123456789
_LCG_MUL = 1664525
_LCG_INC = 1013904223
_LCG_MASK = (1 << 32) - 1
_TWO_OVER_2P32 = 2.0 / (1 << 32)


class BitQuant:
    """带抖动与一阶误差反馈的均匀量化器。

    参数
    ----
    bits: 2..24 的严格 int（bool/浮点/字符串一律拒绝）。
    dither: 非负有限数，单位为 LSB（量化步长）；10**400 这类无法
        无损转 float 的整数同样拒绝。
    """

    def __init__(self, bits, dither):
        if isinstance(bits, bool) or not isinstance(bits, int):
            raise ValueError("bits 必须是 int 类型的整数")
        if not (2 <= bits <= 24):
            raise ValueError("bits 必须落在 [2, 24] 闭区间内")
        if isinstance(dither, bool) or not isinstance(dither, (int, float)):
            raise ValueError("dither 必须是非负有限数值")
        try:
            d = float(dither)
        except OverflowError:
            raise ValueError("dither 幅值超出 float 可表示范围")
        if not math.isfinite(d) or d < 0.0:
            raise ValueError("dither 必须是非负有限数")

        self._bits = bits
        self._dither = d
        self._step = 2.0 ** (-bits)
        self._inv = float(1 << bits)
        self._K = 1 << bits
        self.reset()

    def reset(self):
        """清空误差反馈累加器、累计误差能量与抖动序列状态。"""
        self._acc = 0.0
        self._power = 0.0
        self._rng_state = _LCG_SEED

    def noise_floor(self):
        """理论噪底，取量化步长 2**(-bits)。"""
        return self._step

    def error_power(self):
        """process 累计的内部量化误差平方和 Σ(x-q)²。"""
        return self._power

    def quantize(self, v):
        """单值无状态量化：half-up 舍入到网格并夹到 [-1, 1]。"""
        if isinstance(v, bool) or not isinstance(v, numbers.Real):
            raise ValueError("量化输入必须是实数")
        if v != v or v < -1.0 or v > 1.0:  # v != v 捕获 NaN
            raise ValueError("量化输入必须是 [-1, 1] 内的有限值")
        k = math.floor(v * self._inv + 0.5)
        if k > self._K:
            k = self._K
        elif k < -self._K:
            k = -self._K
        return k * self._step

    def process(self, block):
        """逐样本量化一个序列，返回等长 list。

        递推（一阶误差反馈）：
            x_i = v_i + acc_{i-1} + dither_i
            q_i = clamp(round_half_up(x_i / step)) * step
            acc_i = x_i - q_i
        任一输入非法时整体抛 ValueError 且内部状态保持调用前不变。
        """
        floor = math.floor
        step = self._step
        inv = self._inv
        K = self._K
        acc = self._acc
        power = self._power
        out = []
        append = out.append

        try:
            if self._dither == 0.0:
                for v in block:
                    # 链式比较天然拦截 NaN（NaN 参与比较恒为 False）。
                    if not (-1.0 <= v <= 1.0):
                        raise ValueError("样本必须是 [-1, 1] 内的有限值")
                    x = v + acc
                    k = floor(x * inv + 0.5)
                    if k > K:
                        k = K
                    elif k < -K:
                        k = -K
                    q = k * step
                    acc = x - q
                    power += acc * acc
                    append(q)
            else:
                amp = self._dither * step
                state = self._rng_state
                mul = _LCG_MUL
                inc = _LCG_INC
                mask = _LCG_MASK
                scale = _TWO_OVER_2P32
                for v in block:
                    if not (-1.0 <= v <= 1.0):
                        raise ValueError("样本必须是 [-1, 1] 内的有限值")
                    state = (state * mul + inc) & mask
                    noise = amp * (state * scale - 1.0)  # [-amp, amp)
                    x = v + acc + noise
                    k = floor(x * inv + 0.5)
                    if k > K:
                        k = K
                    elif k < -K:
                        k = -K
                    q = k * step
                    acc = x - q
                    power += acc * acc
                    append(q)
                self._rng_state = state
        except TypeError:
            # 字符串/None/复数等参与数值比较或运算时统一转为 ValueError。
            raise ValueError("序列中存在非数值样本")

        self._acc = acc
        self._power = power
        return out
