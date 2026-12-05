"""BitQuant —— 均匀量化 + 确定性抖动 + 一阶误差反馈（噪声整形）。

信号域为满量程 [-1, 1]。量化网格步长 ``step = 2 ** (-bits)``（bits ∈ [2, 24]），
网格关于 0 对称，且因为 ``1/step = 2 ** bits`` 是 2 的幂，最外层网格点恰好落在
±1，量化输出天然有界。``noise_floor()`` 返回理论噪底（一个 LSB 的步长），即
``2 ** (-bits)``。

结构性设计（硬约束）：

* 类内维护**唯一的误差反馈累加器标量** ``self._acc``：它保存上一样本的量化误差
  ``e = x - q``，下一样本把它加到输入上（``x = v + acc``）。于是
  ``q - v = acc_prev - acc``，重建误差是量化误差的一阶差分，能量被推向高频，
  即误差反馈噪声整形。
* ``process()`` 热路径每样本只有常数次浮点运算（一次乘、一次 floor、一次乘回、
  一次减法、一次平方累加），**不构造码本、不做任何查表**，一百万样本远低于 250ms。
* 抖动使用确定性的 32 位 LCG 伪随机标量状态（固定种子，跨实例可复现），仅在
  ``dither > 0`` 时启用；抖动振幅以 LSB（步长）为单位，叠加在量化器输入端。

边界行为统一为 ``ValueError``：bits 非 2..24 的整数、dither 为负/NaN/无穷/非数值、
``quantize(v)`` 的 v 为 NaN/无穷/越界/非数值。
"""

import math
import numbers

#: bits 合法范围（闭区间）
MIN_BITS = 2
MAX_BITS = 24

#: 满量程边界
FULL_SCALE = 1.0

#: 确定性抖动 LCG 常数（Numerical Recipes 的 32 位 LCG）
_LCG_MULTIPLIER = 1664525
_LCG_INCREMENT = 1013904223
_LCG_MODULUS = 1 << 32
_LCG_MASK = _LCG_MODULUS - 1
_LCG_INV_MOD = 1.0 / float(_LCG_MODULUS)
#: 把 32 位 LCG 整数输出映射到 [-1, 1) 的缩放系数（= 2 / 2**32，精确）
_LCG_BIPOLAR_SCALE = 2.0 * _LCG_INV_MOD
#: 固定种子：保证同参数实例的抖动序列逐样本一致（确定性）
_LCG_SEED = 0x9E3779B9


def _finite_float(value, what):
    """把参数转成有限 float；任何失败都统一抛 ValueError。"""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError("%s 必须是有限实数" % what)
    try:
        result = float(value)
    except (TypeError, OverflowError, ValueError):
        raise ValueError("%s 必须是有限实数" % what)
    if not math.isfinite(result):
        raise ValueError("%s 必须是有限数（不能是 NaN 或无穷）" % what)
    return result


class BitQuant:
    """带抖动与一阶误差反馈的均匀量化器。

    参数
    ----
    bits : int
        量化位数，取 2 到 24 的整数；步长 ``step = 2 ** (-bits)``。
    dither : float
        抖动振幅，以量化步长（LSB）为单位的非负有限数；``0.0`` 表示不加抖动。
    """

    def __init__(self, bits, dither):
        # ---- 构造参数校验：所有非法模式统一抛 ValueError ----
        if (
            not isinstance(bits, int)
            or isinstance(bits, bool)
            or bits < MIN_BITS
            or bits > MAX_BITS
        ):
            raise ValueError("bits 必须是 %d 到 %d 之间的整数" % (MIN_BITS, MAX_BITS))

        dither_value = _finite_float(dither, "dither")
        if dither_value < 0.0:
            raise ValueError("dither 必须是非负有限数，收到 %r" % (dither,))

        self._bits = bits
        self._dither = dither_value

        # 量化步长 / 其倒数 / 满量程对应的网格整数下标（1/step = 2**bits，精确）
        self._step = 2.0 ** (-bits)
        self._inv_step = float(1 << bits)
        self._max_index = 1 << bits

        # 抖动峰值振幅（绝对信号单位）= dither 个 LSB
        self._dither_amplitude = dither_value * self._step

        # ---- 必需的结构状态：误差反馈累加器（单标量），初值 0 ----
        self._acc = 0.0
        # 累计误差平方和（error_power 的数据源）
        self._power = 0.0
        # 抖动伪随机序列的标量状态（LCG），与反馈累加器相互独立
        self._rng_state = _LCG_SEED

    # ------------------------------------------------------------------
    # 内部量化原语：就近取整到对称网格，并把网格下标夹在 [-max_index, max_index]
    # ------------------------------------------------------------------
    def _quantize_grid(self, x):
        """对任意有限实数做网格量化（不做 [-1,1] 输入校验，供反馈热路径使用）。"""
        # round-half-up：k 为网格下标；floor(t + 0.5) 对正负输入都正确就近
        k = math.floor(x * self._inv_step + 0.5)
        if k > self._max_index:
            k = self._max_index
        elif k < -self._max_index:
            k = -self._max_index
        return k * self._step

    # ------------------------------------------------------------------
    # 公开接口
    # ------------------------------------------------------------------
    def quantize(self, v):
        """量化单个样本，返回网格上的 float 量化值。

        这是无状态的量化原语：不读写误差反馈累加器。``v`` 必须是 [-1, 1] 内的
        有限实数；NaN、无穷、越界（|v| > 1）或非数值一律抛 ValueError。
        同参数、同输入的调用结果确定且可复现。
        """
        fv = _finite_float(v, "量化输入 v")
        if fv < -FULL_SCALE or fv > FULL_SCALE:
            raise ValueError("量化输入 v 必须落在 [%g, %g] 内，收到 %r"
                             % (-FULL_SCALE, FULL_SCALE, v))
        return self._quantize_grid(fv)

    def process(self, block):
        """对样本块执行「抖动 + 误差反馈 + 量化」，返回量化值列表。

        每样本的常数次运算流程::

            x = v + acc + dither_sample   # acc 为上一样本的量化误差
            q = quantize_grid(x)          # 就近网格 + 夹到 [-1, 1]
            e = x - q
            acc = e                       # 误差反馈累加器回写（单标量）
            power += e * e

        块内任一采样非法（NaN/无穷/越界/非数值）抛 ValueError；所有累计状态在
        整段处理成功后才提交，因此失败不会留下半截状态。
        """
        step = self._step
        inv_step = self._inv_step
        max_index = self._max_index
        dither_amp = self._dither_amplitude
        use_dither = dither_amp != 0.0
        limit = FULL_SCALE
        neg_limit = -FULL_SCALE
        bipolar_scale = _LCG_BIPOLAR_SCALE

        # 热路径状态全部取为局部变量，避免每样本属性查找
        acc = self._acc
        power = self._power
        rng = self._rng_state

        output = []
        append = output.append
        floor = math.floor

        # 热路径：只用常数次比较/算术。NaN 满足 v != v；inf 与越界由区间比较
        # 捕获；非数值类型的比较 TypeError 在循环边界统一转成 ValueError。
        try:
            for v in block:
                if v != v or v < neg_limit or v > limit:
                    raise ValueError(
                        "block 样本必须是 [%g, %g] 内的有限实数"
                        % (-FULL_SCALE, FULL_SCALE)
                    )

                # ---- 误差反馈：把上一样本误差加到当前输入 ----
                x = v + acc

                # ---- 确定性抖动（LCG 均匀分布于 [-1, 1)，振幅为 dither 个 LSB）----
                if use_dither:
                    rng = (rng * _LCG_MULTIPLIER + _LCG_INCREMENT) & _LCG_MASK
                    x += dither_amp * (rng * bipolar_scale - 1.0)

                # ---- 就近量化到网格并保证有界 ----
                k = floor(x * inv_step + 0.5)
                if k > max_index:
                    k = max_index
                elif k < -max_index:
                    k = -max_index
                q = k * step

                # ---- 量化误差回写累加器，累计误差平方和 ----
                err = x - q
                acc = err
                power += err * err

                append(q)
        except TypeError:
            # 例如字符串/复数等不可与 float 比较或参与算术的样本
            raise ValueError("block 中的样本必须是有限实数") from None

        # 整段成功后提交流式状态
        self._acc = acc
        self._power = power
        self._rng_state = rng
        return output

    def error_power(self):
        """返回自构造（或上次 :meth:`reset`）以来的累计量化误差平方和。"""
        return self._power

    def noise_floor(self):
        """返回理论噪底：均匀量化步长 ``2 ** (-bits)``（一个 LSB）。"""
        return self._step

    def reset(self):
        """清零误差反馈累加器、累计误差平方和与抖动序列状态。

        构造参数（bits、dither）保持不变；复位后处理结果与全新实例逐样本一致。
        """
        self._acc = 0.0
        self._power = 0.0
        self._rng_state = _LCG_SEED
