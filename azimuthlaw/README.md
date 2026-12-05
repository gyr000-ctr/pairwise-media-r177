# azimuthlaw

## 题面（可直接粘贴）

声像器按方位与距离给多声道增益，总功率必须守一。构造参数 channels 为不小于 2 的整数，smooth 为 [0,1) 内有限数，否则抛 ValueError。set_polar(az, el, dist) 设极坐标返回是否成功；gains() 返回各声道增益；process(block) 返回各声道列表；attenuation() 返回距离衰减。边界：方位或仰角越界、距离非正、channels 为 1、smooth 为 1，都要给出确定行为；全部抛 ValueError。硬性能：一百万个样本 process 总耗时不超过 300 毫秒；朴素做法逐样本算三角函数，必然超时。结构性要求：必须维护「方位→增益向量」查表，处理时只做乘加，不得逐样本求三角。 工作目录为仓库内的 azimuthlaw/。 验收：cd azimuthlaw && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd azimuthlaw && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：音视频处理
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
