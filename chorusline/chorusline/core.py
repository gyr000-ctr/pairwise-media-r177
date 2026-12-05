"""合唱效果靠 LFO 调制小数延迟，整数延迟线做不出来漂移感。构造参数 delay_ms 为正有限数，depth_ms 为非负有限数，rate_hz 为正有限数，否则抛 ValueError。process(block) 返回调制延迟结果；delay_at(t) 返回小数延迟采样数；wet_dry() 返回权重对且和为 1；gain() 返回归一化系数。边界：delay_ms 为 0、depth 为负、rate 为 0、样本 NaN，都要给出确定行为；全部抛 ValueError。硬性能：一百万个样本 process 总耗时不超过 300 毫秒；朴素做法对延迟线做卷积，必然超时。结构性要求：必须维护「环形延迟线 + LFO 相位」两结构，读取只做两次相邻插值。"""


class ChorusLine:
    """合唱效果靠 LFO 调制小数延迟，整数延迟线做不出来漂移感。构造参数 delay_ms 为正有限数，depth_ms 为非负有限数，rate_hz 为正有限数，否则抛 ValueError。process(block) 返回调制延迟结果；delay_at(t) 返回小数延迟采样数；wet_dry() 返回权重对且和为 1；gain() 返回归一化系数。边界：delay_ms 为 0、depth 为负、rate 为 0、样本 NaN，都要给出确定行为；全部抛 ValueError。硬性能：一百万个样本 process 总耗时不超过 300 毫秒；朴素做法对延迟线做卷积，必然超时。结构性要求：必须维护「环形延迟线 + LFO 相位」两结构，读取只做两次相邻插值。"""

    def __init__(self, delay_ms, depth_ms, rate_hz):
        """构造"""
        raise NotImplementedError

    def process(self, block):
        """处理"""
        raise NotImplementedError

    def delay_at(self, t):
        """小数延迟"""
        raise NotImplementedError

    def wet_dry(self):
        """权重"""
        raise NotImplementedError

    def gain(self):
        """归一化"""
        raise NotImplementedError

