"""变速重采样（线性插值，流式，O(1) 历史状态）。

核心不变量：

* ``_pos`` 是下一个待输出样本在输入采样坐标中的**小数读取位置**，
  每次输出后只增不减（步进 ``1 / ratio``），从不存在回跳；
* ``_a`` / ``_b`` 是相邻的两个输入样本（移位寄存器中最近的一对），
  任意一次插值只使用这两个标量::

      y = _a + (_b - _a) * frac,   frac = _pos - (k - 1) ∈ [0, 1]

跨 push 时只保存上述三个标量与计数，不缓存任何历史块。
"""

import math

__all__ = ["ResampPhase"]

# 题面规定的开区间边界：ratio ∈ (0.01, 100)。
_RATIO_MIN = 0.01
_RATIO_MAX = 100.0


class ResampPhase:
    """流式线性变速重采样器。

    Parameters
    ----------
    ratio:
        输出采样率 / 输入采样率。必须是正有限数且严格落在
        ``(0.01, 100)`` 内，否则抛 :class:`ValueError`。
    """

    def __init__(self, ratio):
        if not isinstance(ratio, (int, float)):
            raise ValueError("ratio 必须是落在 (0.01, 100) 内的正有限数")
        r = float(ratio)
        if not math.isfinite(r) or not (_RATIO_MIN < r < _RATIO_MAX):
            raise ValueError("ratio 必须是落在 (0.01, 100) 内的正有限数")

        self._ratio = r
        # 每产生一个输出，读取位置在输入坐标上前进的距离。
        self._step = 1.0 / r

        # —— 结构性要求的三个插值标量 ——
        self._pos = 0.0   # 小数读取位置（下一个输出对应的输入坐标）
        self._a = None    # 相邻两样本中的左样本（上一个收到的样本）
        self._b = None    # 相邻两样本中的右样本（最近收到的样本）

        # —— 累计计数 ——
        self._in_count = 0   # 累计收到的有效样本数
        self._consumed = 0   # 已离开两样本窗口的样本数
        self._produced = 0   # 累计产出的输出样本数

    # ------------------------------------------------------------------ API
    def push(self, block):
        """送入一个输入块，返回本次可以确定的输出列表。

        输出位置只依赖已经到达的相邻样本对；样本在热循环中逐个做 NaN
        校验，而实例状态只在整块处理成功后一次性提交，因此块内出现 NaN
        时抛 :class:`ValueError` 且对象状态保持不变。空块返回 ``[]``。
        """
        out = []
        append = out.append

        pos = self._pos
        a = self._a
        b = self._b
        in_count = self._in_count
        produced = self._produced
        step = self._step

        for x in block:
            if x != x:  # NaN 唯一满足自身不相等；先于一切插值运算检出
                raise ValueError("输入样本不允许为 NaN")

            k = in_count          # 当前样本在整条输入流中的全局下标
            in_count += 1

            if k == 0:
                # 第一个样本只能作为窗口左端点预置，尚不足以做两点插值。
                a = x
                b = x
                continue

            # 新样本 x 与上一个样本 b 构成覆盖区间 [k-1, k] 的相邻对。
            left = b
            right = x

            # 取出所有落在该区间右端点以内、且尚未输出的读取位置。
            # pos 由累计输出序号乘以步长得到，单调前进且无累加漂移，
            # 因此不会重复、更不会回跳。
            while pos <= k:
                frac = pos - (k - 1)
                if frac < 0.0:
                    frac = 0.0
                elif frac > 1.0:
                    frac = 1.0  # 浮点边界抖动时钳到右端点，绝不外推
                append(left + (right - left) * frac)
                produced += 1
                pos = produced * step

            a = left
            b = right

        # 两样本窗口中保留最近两个样本：pending = min(累计输入, 2)。
        pending = 2 if in_count >= 2 else in_count
        consumed = in_count - pending

        # 提交状态（热循环全部使用局部标量，结束后一次性写回）。
        self._pos = pos
        self._a = a
        self._b = b
        self._in_count = in_count
        self._consumed = consumed
        self._produced = produced
        return out

    def position(self):
        """返回当前小数读取位置（float，单调不减）。"""
        return float(self._pos)

    def consumed(self):
        """返回累计已消费（离开两样本窗口）的输入样本数（int）。"""
        return int(self._consumed)

    def produced(self):
        """返回累计产出的输出样本数（int）。"""
        return int(self._produced)

    def pending(self):
        """返回尚未消费、仍保留在相邻两样本窗口中的样本数（0/1/2）。"""
        return int(self._in_count - self._consumed)
