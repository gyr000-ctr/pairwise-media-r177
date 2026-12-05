# vadadapt2

## 题面（可直接粘贴）

段结束不能只看门限：要等能量跌到段首峰值的一定比例并保持住才算说完。构造参数 attack 与 hold 为非负整数，floor_min 为 (0,1) 内有限数，drop_ratio 为 (0,1) 内有限数，否则抛 ValueError。push(score) 推一帧返回状态名；state() 返回状态；threshold() 返回当前阈值；segments() 返回语音段起点；segment_peak() 返回当前段峰值。边界：score 越界、score 为 NaN、attack 为 0、floor_min 越界、drop_ratio 越界，都要给出确定行为；全部抛 ValueError。硬性能：五十万帧推送总耗时不超过 300 毫秒；朴素做法回看历史帧求均值，必然超时。结构性要求：必须维护「噪声底 + 阈值 + 段峰值 + 剩余计数 + 状态」五个状态，每帧常数次运算。领域约束：只有能量低于 segment_peak 乘 drop_ratio 且持续 hold 帧，语音段才允许结束。 工作目录为仓库内的 vadadapt2/。 验收：cd vadadapt2 && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd vadadapt2 && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：音视频处理
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
