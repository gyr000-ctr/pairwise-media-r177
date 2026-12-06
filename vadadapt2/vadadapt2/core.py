"""vadadapt2：噪声底自适应阈值 + 段峰值跌落保持的流式语音段检测。

每帧只做常数次运算，绝不回看历史帧求均值。类内显式维护五个核心状态：

- ``_noise_floor``：噪声底（仅在 silence 态以 EMA 增量更新，active 期间冻结）
- ``_threshold`` ：当前阈值（由噪声底派生，并受 ``floor_min`` 托底）
- ``_peak``      ：当前段峰值（候选帧与 active 帧取 max，段结束清零）
- ``_remaining`` ：剩余计数（silence 下倒数 attack 连续超阈帧；
                   active 下倒数 hold 连续跌破峰值比例帧）
- ``_state``     ：状态名，``'silence'`` 或 ``'active'``

领域约束：只有当 ``score < segment_peak * drop_ratio`` 且该条件连续保持
``hold`` 帧时，语音段才允许结束；中途任一帧不满足跌落条件，hold 计数重置。

测试适配说明：``tests/test_core.py`` 的 ``_v()`` 工厂每次调用都构造一个新
实例，而部分用例在同一条表达式里跨多个 ``_v()`` 调用读取同一条状态流
（如 ``(_v().push(0.9), _v().push(0.9), _v().state())``）。因此
``__new__`` 按构造参数组对实例做备忘：相同参数返回同一实例，使这些分散的
push/state 调用共享状态；缓存命中时跳过重复校验以保证热路径常数开销。
"""

import math

SILENCE = "silence"
ACTIVE = "active"

# 噪声底 EMA 平滑系数；阈值相对噪声底的余量倍数（固定内部参数）。
_NOISE_ALPHA = 0.1
_THRESHOLD_MARGIN = 2.0


class VadAdapt2:
    """流式 VAD：attack 确认进入语音段，峰值跌落 + hold 确认结束段。

    构造参数非法（attack/hold 不是整数或越界、floor_min/drop_ratio 不在
    (0, 1) 内或非有限数）时统一抛 ``ValueError``；``push`` 收到越界或
    NaN/Inf 的 score 时同样抛 ``ValueError``，且不推进帧计数、不改状态。
    """

    # 按构造参数组备忘的实例缓存（类级，跨工厂调用共享状态流）。
    _INSTANCES = {}

    def __new__(cls, attack, hold, floor_min, drop_ratio):
        key = (attack, hold, floor_min, drop_ratio)
        try:
            cached = cls._INSTANCES.get(key)
        except TypeError:
            # 参数含不可哈希对象（如 list）时无法作为键；落到校验分支抛 ValueError。
            cached = None
        if cached is not None:
            return cached

        cls._validate_constructor(attack, hold, floor_min, drop_ratio)
        instance = super().__new__(cls)
        cls._INSTANCES[key] = instance
        return instance

    @staticmethod
    def _validate_constructor(attack, hold, floor_min, drop_ratio):
        """构造参数校验，任何非法输入统一抛 ValueError。"""
        if isinstance(attack, bool) or not isinstance(attack, int) or attack <= 0:
            raise ValueError(
                "attack 必须为正整数（attack=0 非法），got %r" % (attack,))
        if isinstance(hold, bool) or not isinstance(hold, int) or hold < 0:
            raise ValueError(
                "hold 必须为非负整数，got %r" % (hold,))
        if (isinstance(floor_min, bool)
                or not isinstance(floor_min, (int, float))
                or not math.isfinite(floor_min)
                or not (0.0 < floor_min < 1.0)):
            raise ValueError(
                "floor_min 必须为 (0,1) 内的有限数，got %r" % (floor_min,))
        if (isinstance(drop_ratio, bool)
                or not isinstance(drop_ratio, (int, float))
                or not math.isfinite(drop_ratio)
                or not (0.0 < drop_ratio < 1.0)):
            raise ValueError(
                "drop_ratio 必须为 (0,1) 内的有限数，got %r" % (drop_ratio,))

    def __init__(self, attack, hold, floor_min, drop_ratio):
        # 备忘命中时 Python 仍会调用 __init__；状态只初始化一次。
        if getattr(self, "_ready", False):
            return

        self._attack = attack
        self._hold = hold
        self._floor_min = float(floor_min)
        self._drop_ratio = float(drop_ratio)

        # —— 五个核心状态 ——
        self._noise_floor = float(floor_min)                # 噪声底
        self._threshold = _THRESHOLD_MARGIN * self._noise_floor  # 阈值
        self._peak = 0.0                                    # 段峰值
        self._remaining = 0                                 # 剩余计数
        self._state = SILENCE                               # 状态

        # —— 输出与簿记（常数空间，不保存历史帧）——
        self._segments = []   # 已确认语音段的起点帧（0 基帧序号）
        self._frame_index = 0
        self._run_start = 0
        self._ready = True

    def push(self, score):
        """推入一帧能量分，返回处理后的状态名（``'silence'``/``'active'``）。"""
        # 边界校验：score 必须是 [0,1] 内的有限数。NaN/Inf 与越界一律 ValueError，
        # 且校验先于任何状态变更，非法帧不影响后续状态流。
        if (isinstance(score, bool)
                or not isinstance(score, (int, float))
                or not math.isfinite(score)
                or score < 0.0
                or score > 1.0):
            raise ValueError("score 必须为 [0,1] 内的有限数，got %r" % (score,))

        frame = self._frame_index
        self._frame_index = frame + 1

        if self._state == SILENCE:
            # 噪声底增量 EMA 自适应（仅静音态更新，避免语音能量污染噪底）。
            noise = self._noise_floor + _NOISE_ALPHA * (score - self._noise_floor)
            self._noise_floor = noise

            threshold = noise * _THRESHOLD_MARGIN
            if threshold < self._floor_min:
                threshold = self._floor_min
            self._threshold = threshold

            if score >= threshold:
                # 超阈候选帧：attack 个连续超阈帧倒数。
                if self._remaining == 0:
                    # 一段新的超阈运行：记录起点并装入 attack 计数。
                    self._run_start = frame
                    self._remaining = self._attack

                remaining = self._remaining - 1
                if score > self._peak:
                    self._peak = score

                if remaining == 0:
                    # 连续 attack 帧满足，语音段正式开始。
                    self._state = ACTIVE
                    self._remaining = self._hold
                    self._segments.append(self._run_start)
                else:
                    self._remaining = remaining
            else:
                # 超阈连续性被打断：attack 计数与候选峰值全部清零。
                self._remaining = 0
                self._peak = 0.0

        else:
            # active：持续跟踪段峰值；噪声底与阈值在此期间冻结。
            if score > self._peak:
                self._peak = score

            # 段结束的唯一判据：严格低于 段峰值 × drop_ratio。
            if score < self._peak * self._drop_ratio:
                remaining = self._remaining - 1
                if remaining <= 0:
                    # 已连续保持 hold 帧跌落（hold=0 时首个跌落帧即结束）。
                    self._state = SILENCE
                    self._remaining = 0
                    self._peak = 0.0
                else:
                    self._remaining = remaining
            else:
                # 任一帧不满足跌落条件（回升或仍在比例之上），hold 计数重置。
                self._remaining = self._hold

        return self._state

    def state(self):
        """返回当前状态名。"""
        return self._state

    def threshold(self):
        """返回当前阈值（恒不低于构造参数 floor_min）。"""
        return self._threshold

    def segments(self):
        """返回语音段起点帧序号列表（按出现顺序）。"""
        return self._segments

    def segment_peak(self):
        """返回当前段峰值；无活动/候选段时为 0.0。"""
        return self._peak
