"""声像器（AzimuthLaw）。

按方位角/仰角/距离给多声道分配增益，保持总功率守一（各声道增益平方和为 1）。

结构性设计：维护「方位 -> 增益向量」查表（LUT）。三角函数只在构造期（各声道
方位）和 set_polar 缓存未命中时计算；process() 热路径上只有查表与乘加，绝不
逐样本求三角。
"""

import math
import numbers

# 方位/仰角合法区间（度）
_AZ_LIMIT = 60.0
_EL_LIMIT = 30.0

# LUT 量化步长（度）：az/el 按此网格量化后作为查表键
_GRID_STEP = 0.25


class AzimuthLaw:
    """多声道等功率声像器。

    channels : 声道数，不小于 2 的整数
    smooth   : 平滑系数，[0, 1) 内有限数；越大声像扩散越宽
    """

    def __init__(self, channels, smooth):
        # ---- 参数校验：全部失败模式统一抛 ValueError ----
        if (
            not isinstance(channels, int)
            or isinstance(channels, bool)
            or channels < 2
        ):
            raise ValueError("channels 必须是不小于 2 的整数")
        if (
            not isinstance(smooth, numbers.Real)
            or isinstance(smooth, bool)
            or not math.isfinite(smooth)
            or not (0.0 <= float(smooth) < 1.0)
        ):
            raise ValueError("smooth 必须是 [0, 1) 内的有限数")

        self._channels = int(channels)
        self._smooth = float(smooth)
        # 锐度指数：smooth=0 -> 2（较聚焦），smooth 趋近 1 -> 趋近 0（全向扩散）
        self._power = 2.0 * (1.0 - self._smooth)

        # 各声道扬声器均匀排布在水平圆周上，方向向量只算一次（构造期三角函数）
        base = 2.0 * math.pi / self._channels
        self._spk_x = tuple(math.cos(base * i) for i in range(self._channels))
        self._spk_y = tuple(math.sin(base * i) for i in range(self._channels))

        # 「方位 -> 增益向量」查表：
        # _gain_lut[方位角量化键][仰角量化键] = 归一化增益元组
        self._gain_lut = {}

        # 默认极坐标（正前方、单位距离），保证未 set_polar 时状态也是确定的
        self._az = 0.0
        self._el = 0.0
        self._dist = 1.0
        self._gains = self._lookup_gains(0.0, 0.0)
        self._attenuation = 1.0

    # ------------------------------------------------------------------
    # 查表与增益计算（三角函数只出现在这里，每个量化方位最多计算一次）
    # ------------------------------------------------------------------
    def _lookup_gains(self, az, el):
        az_key = int(round(az / _GRID_STEP))
        el_key = int(round(el / _GRID_STEP))
        az_table = self._gain_lut.get(az_key)
        if az_table is not None:
            cached = az_table.get(el_key)
            if cached is not None:
                return cached
        else:
            az_table = {}
            self._gain_lut[az_key] = az_table

        # 声源单位方向向量（az/el 为度）
        az_r = math.radians(az)
        el_r = math.radians(el)
        cos_el = math.cos(el_r)
        dx = cos_el * math.cos(az_r)
        dy = cos_el * math.sin(az_r)
        dz = math.sin(el_r)

        power = self._power
        weights = []
        for sx, sy in zip(self._spk_x, self._spk_y):
            # 扬声器在水平面上（z=0），点积即方向余弦
            dot = dx * sx + dy * sy
            if dot > 0.0:
                weights.append(dot ** power)
            else:
                weights.append(0.0)

        norm = math.sqrt(sum(w * w for w in weights))
        if norm == 0.0:
            # 理论上在合法方位区间内不会发生；保留确定性兜底：等功率全向
            uniform = 1.0 / math.sqrt(self._channels)
            gains = tuple(uniform for _ in range(self._channels))
        else:
            gains = tuple(w / norm for w in weights)

        az_table[el_key] = gains
        return gains

    # ------------------------------------------------------------------
    def set_polar(self, az, el, dist):
        """设置极坐标。成功返回 True；任何参数非法抛 ValueError。"""
        if (
            not isinstance(az, numbers.Real)
            or isinstance(az, bool)
            or not math.isfinite(float(az))
            or not (-_AZ_LIMIT <= float(az) <= _AZ_LIMIT)
        ):
            raise ValueError("方位角 az 必须是 [-60, 60] 度内的有限数")
        if (
            not isinstance(el, numbers.Real)
            or isinstance(el, bool)
            or not math.isfinite(float(el))
            or not (-_EL_LIMIT <= float(el) <= _EL_LIMIT)
        ):
            raise ValueError("仰角 el 必须是 [-30, 30] 度内的有限数")
        if (
            not isinstance(dist, numbers.Real)
            or isinstance(dist, bool)
            or not math.isfinite(float(dist))
            or float(dist) <= 0.0
        ):
            raise ValueError("距离 dist 必须是正数")

        az, el, dist = float(az), float(el), float(dist)
        self._az = az
        self._el = el
        self._dist = dist
        # 查表取增益向量（命中则无任何三角函数调用）
        self._gains = self._lookup_gains(az, el)
        # 距离衰减：参考距离 1，单位距离以内不放大
        self._attenuation = 1.0 if dist <= 1.0 else 1.0 / dist
        return True

    def gains(self):
        """返回当前方位的各声道增益（平方和恒为 1）。"""
        return self._gains

    def attenuation(self):
        """返回当前距离衰减量，取值范围 (0, 1]。"""
        return self._attenuation

    def process(self, block):
        """对输入样本块做声像处理。

        热路径只有查表后的逐样本乘加，不调用任何三角函数。
        返回长度为 channels 的列表，每个元素是对应声道的输出列表。
        样本中出现 NaN 时抛 ValueError。
        """
        # NaN 是唯一不等于自身的浮点值
        if any(x != x for x in block):
            raise ValueError("输入样本不能包含 NaN")

        att = self._attenuation
        return [
            [x * g * att for x in block]
            for g in self._gains
        ]
