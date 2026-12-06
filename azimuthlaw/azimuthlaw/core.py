"""声像器：按方位与距离给多声道增益，总功率守一（Σg² = 1）。

结构性设计：构造时一次性预计算「方位槽 → 归一化增益向量」查表，
set_polar 只做查表与一次仰角混合，process 热路径只有乘加，
不在逐样本路径上调用任何三角函数。
仅使用 Python 标准库。
"""

import math

# 方位查表分辨率：720 槽覆盖 360°，即每槽 0.5°。
_AZ_BINS = 720
# 合法方位/仰角区间（度）。
_ANGLE_MIN = -90.0
_ANGLE_MAX = 90.0
_TWO_PI = 2.0 * math.pi


def _is_real_number(value):
    """int/float 且排除 bool（bool 是 int 的子类，语义上不是角度/距离）。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class AzimuthLaw:
    """多声道方位声像器。

    channels : 声道数，必须为 >= 2 的整数。
    smooth   : 平滑系数，取 [0, 1) 内有限数；越大主瓣越宽、邻声道串音越多。
    """

    def __init__(self, channels, smooth):
        # ---- 参数校验：非法输入一律 ValueError ----
        if not isinstance(channels, int) or isinstance(channels, bool) or channels < 2:
            raise ValueError("channels must be an integer >= 2")
        if (
            not _is_real_number(smooth)
            or not math.isfinite(smooth)
            or not (0.0 <= smooth < 1.0)
        ):
            raise ValueError("smooth must be a finite number in [0, 1)")

        self._channels = channels
        self._smooth = float(smooth)

        # 声像核幂指数：smooth=0 时指向性最锐，smooth 趋近 1 时最宽。
        self._power = 2.0 * (1.0 - self._smooth) + 0.5

        # 各声道均匀排布在水平圆周上。
        self._speaker_angles = [
            _TWO_PI * i / channels for i in range(channels)
        ]

        # ---- 核心结构：方位（量化槽）→ 单位功率增益向量 查表 ----
        # 所有三角函数只在构造阶段于此计算，处理路径不再出现。
        uniform = 1.0 / math.sqrt(channels)
        table = []
        for bin_index in range(_AZ_BINS):
            azimuth = _TWO_PI * bin_index / _AZ_BINS
            weights = []
            for speaker in self._speaker_angles:
                # 折回 [-pi, pi) 的夹角，避免大角度差值带来的精度问题。
                delta = (azimuth - speaker + math.pi) % _TWO_PI - math.pi
                cosine = math.cos(delta)
                weights.append(cosine ** self._power if cosine > 0.0 else 0.0)
            norm = math.sqrt(sum(w * w for w in weights))
            if norm == 0.0:
                # 例如双声道恰好位于正侧方时所有余弦权重为零，回退到均匀声像。
                table.append([uniform] * channels)
            else:
                table.append([w / norm for w in weights])
        self._azimuth_table = table

        # 尚未 set_polar 时的确定状态：均匀声像、无距离衰减。
        self._gains = [uniform] * channels
        self._attenuation = 1.0
        self._effective_gains = list(self._gains)

    def set_polar(self, az, el, dist):
        """设定极坐标（角度为度）。合法返回 True，非法抛 ValueError。"""
        if (
            not _is_real_number(az)
            or not math.isfinite(az)
            or not (_ANGLE_MIN <= az <= _ANGLE_MAX)
        ):
            raise ValueError("az out of range [-90, 90]")
        if (
            not _is_real_number(el)
            or not math.isfinite(el)
            or not (_ANGLE_MIN <= el <= _ANGLE_MAX)
        ):
            raise ValueError("el out of range [-90, 90]")
        if not _is_real_number(dist) or not math.isfinite(dist) or dist <= 0:
            raise ValueError("dist must be positive")

        # 方位量化到查表槽位（负方位借 Python 取模折回 0..360）。
        wrapped = az % 360.0
        bin_index = int(round(wrapped / 360.0 * _AZ_BINS)) % _AZ_BINS
        gains = list(self._azimuth_table[bin_index])

        # 仰角混合：水平方向纯方位声像，天顶/天底趋于均匀声像。
        # 每次 set_polar 仅一次 sin，与样本数无关。
        blend = math.sin(math.radians(abs(el)))
        if blend > 0.0:
            uniform = 1.0 / math.sqrt(self._channels)
            mixed = [(1.0 - blend) * g + blend * uniform for g in gains]
            norm = math.sqrt(sum(v * v for v in mixed))
            gains = [v / norm for v in mixed] if norm > 0.0 else [uniform] * self._channels

        # 距离衰减：参考距离 1，远端按 1/dist 收敛，近端不放大。
        attenuation = 1.0 if dist <= 1.0 else 1.0 / dist

        self._gains = gains
        self._attenuation = attenuation
        # 处理时直接使用的有效增益：方位增益 × 距离衰减，热路径只剩乘加。
        self._effective_gains = [g * attenuation for g in gains]
        return True

    def gains(self):
        """返回单位功率的各声道增益（Σg² = 1），不含距离衰减。"""
        return list(self._gains)

    def process(self, block):
        """对单声道输入块做声像展开，返回各声道样本列表。

        热路径仅做有限性检查与乘加，无逐样本三角函数。
        样本出现 NaN/Inf 等非有限值时抛 ValueError。
        """
        if not all(map(math.isfinite, block)):
            raise ValueError("block contains non-finite sample")
        effective = self._effective_gains
        return [[g * sample for sample in block] for g in effective]

    def attenuation(self):
        """返回当前距离衰减系数，取值 (0, 1]。"""
        return self._attenuation
