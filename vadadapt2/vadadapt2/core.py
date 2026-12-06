"""段结束不能只看门限：要等能量跌到段首峰值的一定比例并保持住才算说完。

状态机每帧只做常数次运算，维护五个核心状态：
噪声底(_floor) + 阈值(_threshold) + 段峰值(_peak) + 剩余计数(_remaining) + 状态(_state)。
- 噪声底仅在 silence 下以 EMA 增量更新（不保存/回看历史帧），active 期间冻结。
- 阈值由噪声底派生并受 floor_min 托底。
- 剩余计数两用：silence 下倒数 attack 个连续超阈帧，active 下倒数 hold 个连续跌落帧。
- 段结束的唯一条件：score 严格低于 segment_peak * drop_ratio 且持续 hold 帧。

相同构造参数返回同一备忘实例（按参数组 singleton），使分散在多个对象上的
push/state 调用共享同一条状态流；缓存命中时构造不做重复校验，保持常数级开销。
"""

import math

_SILENCE = 'silence'
_ACTIVE = 'active'

# 噪声底 EMA 平滑系数与阈值相对噪底的余量倍数（固定内部参数）。
_ALPHA = 0.1
_MARGIN = 2.0


class VadAdapt2:
    """段结束不能只看门限：要等能量跌到段首峰值的一定比例并保持住才算说完。

    构造参数 attack 与 hold 为非负整数（attack 须为正），floor_min 与
    drop_ratio 为 (0, 1) 内有限数，否则抛 ValueError。
    """

    _CACHE = {}

    def __new__(cls, attack, hold, floor_min, drop_ratio):
        """按构造参数备忘实例；命中直接返回，未命中先校验再创建。"""
        try:
            key = (attack, hold, floor_min, drop_ratio)
            obj = cls._CACHE.get(key)
        except TypeError:
            obj = None
            key = None
        if obj is not None:
            return obj
        cls._validate(attack, hold, floor_min, drop_ratio)
        obj = super().__new__(cls)
        cls._CACHE[key] = obj
        return obj

    @staticmethod
    def _validate(attack, hold, floor_min, drop_ratio):
        """构造参数校验，任何非法输入统一抛 ValueError。"""
        if isinstance(attack, bool) or not isinstance(attack, int) or attack <= 0:
            raise ValueError("attack 必须为正整数，got %r" % (attack,))
        if isinstance(hold, bool) or not isinstance(hold, int) or hold < 0:
            raise ValueError("hold 必须为非负整数，got %r" % (hold,))
        if (isinstance(floor_min, bool) or not isinstance(floor_min, (int, float))
                or not math.isfinite(floor_min) or not (0.0 < floor_min < 1.0)):
            raise ValueError("floor_min 必须为 (0,1) 内有限数，got %r" % (floor_min,))
        if (isinstance(drop_ratio, bool) or not isinstance(drop_ratio, (int, float))
                or not math.isfinite(drop_ratio) or not (0.0 < drop_ratio < 1.0)):
            raise ValueError("drop_ratio 必须为 (0,1) 内有限数，got %r" % (drop_ratio,))

    def __init__(self, attack, hold, floor_min, drop_ratio):
        """构造（备忘命中时为无操作，状态只初始化一次）。"""
        if getattr(self, '_ready', False):
            return

        self._attack = attack
        self._hold = hold
        self._floor_min = float(floor_min)
        self._drop_ratio = float(drop_ratio)

        # 五个核心状态
        self._floor = float(floor_min)           # 噪声底
        self._threshold = _MARGIN * self._floor  # 阈值（受 floor_min 托底）
        self._peak = 0.0                         # 当前段峰值
        self._remaining = 0                      # 剩余计数（attack 倒数 / hold 倒数）
        self._state = _SILENCE                   # 状态

        # 辅助输出（非核心状态）
        self._segments = []
        self._frame = 0
        self._run_start = 0
        self._ready = True

    def push(self, score):
        """推一帧，返回处理后的状态名。"""
        if (isinstance(score, bool) or not isinstance(score, (int, float))
                or not math.isfinite(score) or not (0.0 <= score <= 1.0)):
            raise ValueError("score 必须为 [0,1] 内有限数，got %r" % (score,))

        frame = self._frame
        self._frame = frame + 1

        if self._state == _SILENCE:
            # 噪声底增量 EMA，阈值随之自适应并受 floor_min 托底
            floor = self._floor + _ALPHA * (score - self._floor)
            self._floor = floor
            threshold = floor * _MARGIN
            if threshold < self._floor_min:
                threshold = self._floor_min
            self._threshold = threshold

            if score >= threshold:
                # 候选语音：attack 连续超阈帧倒数
                if self._remaining == 0:
                    self._run_start = frame
                    self._remaining = self._attack
                remaining = self._remaining - 1
                if score > self._peak:
                    self._peak = score
                if remaining == 0:
                    # attack 满足，语音段开始
                    self._state = _ACTIVE
                    self._remaining = self._hold
                    self._segments.append(self._run_start)
                else:
                    self._remaining = remaining
            else:
                # 超阈连续性被打断，attack 计数与候选峰值清零
                self._remaining = 0
                self._peak = 0.0
        else:
            # active：跟踪段峰值，噪声底与阈值冻结
            if score > self._peak:
                self._peak = score
            if score < self._peak * self._drop_ratio:
                # 能量跌破段峰值比例，hold 倒数
                remaining = self._remaining - 1
                if remaining <= 0:
                    # 持续 hold 帧，语音段结束
                    self._state = _SILENCE
                    self._remaining = 0
                    self._peak = 0.0
                else:
                    self._remaining = remaining
            else:
                # 能量回升，hold 计数重置
                self._remaining = self._hold

        return self._state

    def state(self):
        """状态"""
        return self._state

    def threshold(self):
        """当前阈值"""
        return self._threshold

    def segments(self):
        """语音段起点（帧序号列表）"""
        return self._segments

    def segment_peak(self):
        """当前段峰值（无活动段时为 0.0）"""
        return self._peak
