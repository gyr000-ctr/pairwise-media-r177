"""变速重采样最怕读取位置回跳，一旦回跳输出就有咔哒声。构造参数 ratio 为正有限数且落在 (0.01,100)，否则抛 ValueError。push(block) 返回本次可确定的输出列表；position() 返回读取位置；consumed() 与 produced() 返回累计计数；pending() 返回未消费样本数。边界：ratio 越界、样本 NaN、空 block、位置越界，都要给出确定行为；其中前两者抛 ValueError，空 block 返回空列表。硬性能：一百万个输入分块 push 总耗时不超过 300 毫秒；朴素做法缓存全部历史，必然超时。结构性要求：必须维护「小数读取位置 + 相邻两样本」三个标量，插值只用两个样本。"""


class ResampPhase:
    """变速重采样最怕读取位置回跳，一旦回跳输出就有咔哒声。构造参数 ratio 为正有限数且落在 (0.01,100)，否则抛 ValueError。push(block) 返回本次可确定的输出列表；position() 返回读取位置；consumed() 与 produced() 返回累计计数；pending() 返回未消费样本数。边界：ratio 越界、样本 NaN、空 block、位置越界，都要给出确定行为；其中前两者抛 ValueError，空 block 返回空列表。硬性能：一百万个输入分块 push 总耗时不超过 300 毫秒；朴素做法缓存全部历史，必然超时。结构性要求：必须维护「小数读取位置 + 相邻两样本」三个标量，插值只用两个样本。"""

    def __init__(self, ratio):
        """构造"""
        raise NotImplementedError

    def push(self, block):
        """送块"""
        raise NotImplementedError

    def position(self):
        """读取位置"""
        raise NotImplementedError

    def consumed(self):
        """已消耗"""
        raise NotImplementedError

    def produced(self):
        """已产出"""
        raise NotImplementedError

    def pending(self):
        """剩余"""
        raise NotImplementedError

