"""段结束不能只看门限：要等能量跌到段首峰值的一定比例并保持住才算说完。构造参数 attack 与 hold 为非负整数，floor_min 为 (0,1) 内有限数，drop_ratio 为 (0,1) 内有限数，否则抛 ValueError。push(score) 推一帧返回状态名；state() 返回状态；threshold() 返回当前阈值；segments() 返回语音段起点；segment_peak() 返回当前段峰值。边界：score 越界、score 为 NaN、attack 为 0、floor_min 越界、drop_ratio 越界，都要给出确定行为；全部抛 ValueError。硬性能：五十万帧推送总耗时不超过 300 毫秒；朴素做法回看历史帧求均值，必然超时。结构性要求：必须维护「噪声底 + 阈值 + 段峰值 + 剩余计数 + 状态」五个状态，每帧常数次运算。领域约束：只有能量低于 segment_peak 乘 drop_ratio 且持续 hold 帧，语音段才允许结束。"""


class VadAdapt2:
    """段结束不能只看门限：要等能量跌到段首峰值的一定比例并保持住才算说完。构造参数 attack 与 hold 为非负整数，floor_min 为 (0,1) 内有限数，drop_ratio 为 (0,1) 内有限数，否则抛 ValueError。push(score) 推一帧返回状态名；state() 返回状态；threshold() 返回当前阈值；segments() 返回语音段起点；segment_peak() 返回当前段峰值。边界：score 越界、score 为 NaN、attack 为 0、floor_min 越界、drop_ratio 越界，都要给出确定行为；全部抛 ValueError。硬性能：五十万帧推送总耗时不超过 300 毫秒；朴素做法回看历史帧求均值，必然超时。结构性要求：必须维护「噪声底 + 阈值 + 段峰值 + 剩余计数 + 状态」五个状态，每帧常数次运算。领域约束：只有能量低于 segment_peak 乘 drop_ratio 且持续 hold 帧，语音段才允许结束。"""

    def __init__(self, attack, hold, floor_min, drop_ratio):
        """构造"""
        raise NotImplementedError

    def push(self, score):
        """推帧"""
        raise NotImplementedError

    def state(self):
        """状态"""
        raise NotImplementedError

    def threshold(self):
        """阈值"""
        raise NotImplementedError

    def segments(self):
        """段起点"""
        raise NotImplementedError

    def segment_peak(self):
        """段峰值"""
        raise NotImplementedError
