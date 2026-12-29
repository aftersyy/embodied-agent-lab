# 具身智能评测与数据生成

**[在线作品集](https://aftersyy.github.io/embodied-agent-lab/)**　·　[实验工作包](https://github.com/aftersyy/embodied-agent-lab/releases/tag/v3.0.0)　·　[数据与代码](https://github.com/aftersyy/embodied-agent-lab)

[![机器人主动触觉探索评测及两种视频生成结果](docs/media/cover.png)](https://aftersyy.github.io/embodied-agent-lab/)

| 项目 | 设计 | 实验 | 结果与分析 |
| --- | --- | --- | --- |
| 01 · 机器人主动触觉探索能力评测 | [评测设计](https://aftersyy.github.io/embodied-agent-lab/rua/) | [十项任务演示](https://aftersyy.github.io/embodied-agent-lab/rua/tasks.html) | [评测结果](https://aftersyy.github.io/embodied-agent-lab/rua/results.html) · [模型分析](https://aftersyy.github.io/embodied-agent-lab/rua/analysis.html) |
| 02 · 代码生成与 WAN 3 视频生成对比 | [实验设计](https://aftersyy.github.io/embodied-agent-lab/video/) | [仓储抓取](https://aftersyy.github.io/embodied-agent-lab/video/warehouse.html) · [早餐制作](https://aftersyy.github.io/embodied-agent-lab/video/breakfast.html) | [方法对比](https://aftersyy.github.io/embodied-agent-lab/video/comparison.html) |

## 01　机器人主动触觉探索能力评测

[实验报告](docs/reports/materialsense.pdf) · [实测附录](https://aftersyy.github.io/embodied-agent-lab/reports/logs.html) · [评测代码与题库](materialsense/) · [逐组数据](materialsense/data/四模型逐组明细.csv) · [操作记录](materialsense/data/steps.csv)

视觉信息不足时，机器人需要主动选择检测方法，控制机械手取得有效读数，再根据反馈调整探索策略。我在统一的 RUA 框架下构建 MaterialSense-Bench，固定题面、初始观测、执行接口、工具与操作限制。GPT、Kimi、DeepSeek 和 Qwen 各完成 270 组常规任务与 60 组干扰对照，共 1,320 组、1,369 次有效尝试、4,835 个步骤。

- [无动作提示的 D5 专项](https://aftersyy.github.io/embodied-agent-lab/rua/#d5)分别考察单次测量的动作选择与两次测量的探索顺序。同一工位下，改变目标可对照按压、称重与滑动。G03 和 G07 使用相同的候选表，模型根据按压结果选择不同的第二步动作。
- [五项能力对比](https://aftersyy.github.io/embodied-agent-lab/rua/results.html#radar)分别统计信息需求判断、探索动作选择、探索动作执行、根据反馈调整与约束下的决策。四款模型在 18 组单步题中都选对动作。在共同选对首测方法的 45 组任务中，分别取得 41、33、31 和 33 组有效读数。
- [首轮通过率](https://aftersyy.github.io/embodied-agent-lab/rua/results.html#score)依次为 91.5%、83.7%、83.0% 和 81.9%。D5 专项中 GPT 通过 50 / 54 组，其余三款各通过 32 组。D9 装配验收中，Kimi 和 DeepSeek 各通过 24 / 24 组，GPT 通过 16 组，Qwen 通过 22 组。
- [G03 同题分析](https://aftersyy.github.io/embodied-agent-lab/rua/analysis.html#case)结合模型指令、仿真回放与设备读数，分别定位首测顺序、按压力度与扫纹轨迹造成的失分。D9 使用仿真工位检测记录，D10 回放三块皮革的真实测量数据。

## 02　代码生成与 WAN 3 视频生成对比

[实验报告](docs/reports/video.pdf) · [生成与分析代码](video/) · [实验指令](video/prompts/) · [逐帧测量](video/data/)

本次实验针对真机数据泛化。将同一段机器人操作视频分别交给 Codex 与 Blender 重建渲染、WAN 3 直接编辑，两种方法均要求仅更换环境，保留原有动作轨迹与时序。

- [仓储抓取](https://aftersyy.github.io/embodied-agent-lab/video/warehouse.html#space)使用 3.83 秒的头部、左腕与右腕同步视频。代码生成使用同一三维场景，能够核对货架的投影。WAN 3 的瓶身反光和标签更接近实拍。右腕完全遮挡的 23 帧中，代码版保留真机前景后，RGB 平均绝对差从 64.48 降至 1.82。
- [早餐制作](https://aftersyy.github.io/embodied-agent-lab/video/breakfast.html#texture)使用 38.10 秒单目视频。第 37 秒与第 6 秒相比，台面相邻像素灰度差在代码版为 0.96 倍，在 WAN 3 木台面版为 4.45 倍。右夹爪经过装盘检测区时，代码版提前 0.10 秒，三种 WAN 3 编辑均滞后 0.64 秒。
- [抓壶接触修正](https://aftersyy.github.io/embodied-agent-lab/video/breakfast.html#contact)比较代码迭代前后 15 帧的转轴投影，平均偏差从 44.8 降至 12.4 像素。该指标没有对 WAN 3 做同口径标注，且无法验证真实夹持力。
- [方法对比](https://aftersyy.github.io/embodied-agent-lab/video/comparison.html)汇总两种方法的生成效果、耗时、可扩展性和复现条件。训练数据筛选与新场地操作成功率验证属于后续方案。

## 离线打开与复算

下载[完整仓库](https://github.com/aftersyy/embodied-agent-lab/archive/refs/heads/main.zip)或任一[独立工作包](https://github.com/aftersyy/embodied-agent-lab/releases/tag/v3.0.0)，完整解压后在浏览器打开 `docs/index.html`。本地交互和回放不需要服务器。Python 3.10 及以上版本可在解压目录运行以下命令，无需联网、安装依赖或调用模型。

```bash
python3 tools/verify.py
```

| 下载 | 内容 |
|---|---|
| [materialsense-bench.zip](https://github.com/aftersyy/embodied-agent-lab/releases/download/v3.0.0/materialsense-bench.zip) | 第一题四个页面、40 段同题演示、报告、实验短片、附录、逐步回放、题库、仿真与评分代码、匿名记录 |
| [video-generation.zip](https://github.com/aftersyy/embodied-agent-lab/releases/download/v3.0.0/video-generation.zip) | 第二题四个页面、报告与网页排版稿、七段剪辑对照、报告截图、脚本、提示词、逐帧统计 |
| [step-replays.zip](https://github.com/aftersyy/embodied-agent-lab/releases/download/v3.0.0/step-replays.zip) | 第一题可选的逐步素材，含按内容去重的 1,255 段仿真视频与 1,180 张图像，按步骤表路径组织 |

如需核对附加素材，把 `step-replays.zip` 放在完整仓库或第一题工作包根目录，运行 `python3 tools/verify.py --replays step-replays.zip`。完整仓库中可使用 `python3 tools/verify.py --write` 从数据表更新图表数值。使用 Git 克隆后，在仓库根目录执行 `python3 tools/package.py ../packages` 可从当前提交生成两份独立工作包。

## 公开范围

- 第一题的 Panda 和 Shadow Hand 仿真几何来自 MuJoCo Menagerie，保留[各自许可与来源](materialsense/models/)。公开目录不包含模型服务凭证和网络会话。
- 第二题公开报告截图、剪辑对照、分析代码和派生统计。真机原片、机器人模型、包含模型的场景工程与原始轨迹留在本地。公开表格可独立复算指标，重新渲染和从像素提取测量值需要相应源文件。
