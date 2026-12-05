"""声像器按方位与距离给多声道增益，总功率必须守一。构造参数 channels 为不小于 2 的整数，smooth 为 [0,1) 内有限数，否则抛 ValueError。set_polar(az, el, dist) 设极坐标返回是否成功；gains() 返回各声道增益；process(block) 返回各声道列表；attenuation() 返回距离衰减。边界：方位或仰角越界、距离非正、channels 为 1、smooth 为 1，都要给出确定行为；全部抛 ValueError。硬性能：一百万个样本 process 总耗时不超过 300 毫秒；朴素做法逐样本算三角函数，必然超时。结构性要求：必须维护「方位→增益向量」查表，处理时只做乘加，不得逐样本求三角。"""


class AzimuthLaw:
    """声像器按方位与距离给多声道增益，总功率必须守一。构造参数 channels 为不小于 2 的整数，smooth 为 [0,1) 内有限数，否则抛 ValueError。set_polar(az, el, dist) 设极坐标返回是否成功；gains() 返回各声道增益；process(block) 返回各声道列表；attenuation() 返回距离衰减。边界：方位或仰角越界、距离非正、channels 为 1、smooth 为 1，都要给出确定行为；全部抛 ValueError。硬性能：一百万个样本 process 总耗时不超过 300 毫秒；朴素做法逐样本算三角函数，必然超时。结构性要求：必须维护「方位→增益向量」查表，处理时只做乘加，不得逐样本求三角。"""

    def __init__(self, channels, smooth):
        """构造"""
        raise NotImplementedError

    def set_polar(self, az, el, dist):
        """设极坐标"""
        raise NotImplementedError

    def gains(self):
        """增益"""
        raise NotImplementedError

    def process(self, block):
        """处理"""
        raise NotImplementedError

    def attenuation(self):
        """衰减"""
        raise NotImplementedError

