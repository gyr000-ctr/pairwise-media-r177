"""量化加抖动与误差反馈能把噪声推向高频，但步长与有界性必须成立。构造参数 bits 取 2 到 24 的整数，dither 为非负有限数，否则抛 ValueError。quantize(v) 返回量化值；process(block) 返回列表；error_power() 返回累计误差平方和；noise_floor() 返回理论噪底。边界：bits 越界、dither 为负、v 越界、v 为 NaN，都要给出确定行为；全部抛 ValueError。硬性能：一百万个样本 process 总耗时不超过 250 毫秒；朴素做法预热码本，必然超时。结构性要求：必须维护「误差反馈累加器」单标量，每样本常数次运算，不得查表。"""


class BitQuant:
    """量化加抖动与误差反馈能把噪声推向高频，但步长与有界性必须成立。构造参数 bits 取 2 到 24 的整数，dither 为非负有限数，否则抛 ValueError。quantize(v) 返回量化值；process(block) 返回列表；error_power() 返回累计误差平方和；noise_floor() 返回理论噪底。边界：bits 越界、dither 为负、v 越界、v 为 NaN，都要给出确定行为；全部抛 ValueError。硬性能：一百万个样本 process 总耗时不超过 250 毫秒；朴素做法预热码本，必然超时。结构性要求：必须维护「误差反馈累加器」单标量，每样本常数次运算，不得查表。"""

    def __init__(self, bits, dither):
        """构造"""
        raise NotImplementedError

    def quantize(self, v):
        """量化"""
        raise NotImplementedError

    def process(self, block):
        """批量"""
        raise NotImplementedError

    def error_power(self):
        """误差能量"""
        raise NotImplementedError

    def noise_floor(self):
        """噪底"""
        raise NotImplementedError

