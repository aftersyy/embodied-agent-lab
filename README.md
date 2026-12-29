# 具身智能评测与数据生成

**[打开交互作品集](https://aftersyy.github.io/embodied-agent-lab/)**　·　[四模型同题回放](https://aftersyy.github.io/embodied-agent-lab/rua/analysis.html#case)　·　[逐帧换景对照](https://aftersyy.github.io/embodied-agent-lab/video/warehouse.html#viewer)　·　[下载独立工作包](https://github.com/aftersyy/embodied-agent-lab/releases/tag/v2.0.0)

[![具身智能评测与数据生成，机械臂触觉工位](docs/media/cover.png)](https://aftersyy.github.io/embodied-agent-lab/)

我从两类容易被最终结果掩盖的问题出发，分别搭建触觉评测和机器人视频换景实验。前者追踪一次判断经历了哪些操作，后者检查一次换景保留了哪些动作信息。

| 实验 | 研究问题 | 资料 |
|---|---|---|
| 01 · MaterialSense-Bench | 机器人选对样品时，手里的证据够吗？ | [方法与代码](materialsense/) · [11 页报告](docs/reports/materialsense.pdf) · [交互附录](https://aftersyy.github.io/embodied-agent-lab/reports/logs.html) |
| 02 · Blender × WAN 3 | 给真机示范换个场景，原有的动作标签还能用吗？ | [方法与代码](video/) · [4 页报告](docs/reports/video.pdf) · [换景指令](video/prompts/) |

## 阅读路线

| 研究 | 01 · 动机与实验设计 | 02 · 实践 | 03 · 结果 | 04 · 诊断与改进 |
| --- | --- | --- | --- | --- |
| 触觉评测 | [为什么让模型自己测](https://aftersyy.github.io/embodied-agent-lab/rua/) | [10 项任务回放](https://aftersyy.github.io/embodied-agent-lab/rua/tasks.html) | [五维雷达与同题配对](https://aftersyy.github.io/embodied-agent-lab/rua/results.html) | [四款模型的差异](https://aftersyy.github.io/embodied-agent-lab/rua/analysis.html#profiles) |
| 视频生成 | [换景后的数据怎么用](https://aftersyy.github.io/embodied-agent-lab/video/) | [仓储三机位](https://aftersyy.github.io/embodied-agent-lab/video/warehouse.html) | [早餐长序列](https://aftersyy.github.io/embodied-agent-lab/video/breakfast.html) | [按用途选择生成方式](https://aftersyy.github.io/embodied-agent-lab/video/comparison.html) |

## 01　四款模型做同一套触觉任务

我把来料质检、装配验收和签样匹配放进 RUA（uni-robot-agent）框架。GPT、Kimi、DeepSeek、Qwen 各做 270 组常规任务和 60 组干扰对照，共 1,320 组、1,369 次有效尝试和 4,835 个步骤。网页可切换首轮、重试、加入对照和无提示 D5 四种统计口径。

- **看动作与扣分。** [双指搬运](https://aftersyy.github.io/embodied-agent-lab/rua/tasks.html#d7)里，模型都读出 215 g，提起与放下时的峰值力却不同。任务页覆盖 D1–D7、无策略提示 D5、D9 与 D10。前八项按工单拼接仿真步骤，后两项按记录绘制动态读数。
- **从一次决策看起。** [G03 工单](https://aftersyy.github.io/embodied-agent-lab/rua/analysis.html#case)只有两次检测机会。先试试按压、称重或扫纹，再对照四款模型的动作、读数、提交与扣分原因。
- **从结果追到执行。** 四款模型在常规首轮分别通过 247、226、224、221 组。无提示 D5 有 [29 组答案正确却未通过](https://aftersyy.github.io/embodied-agent-lab/reports/logs.html#overview/check)。在共同取得有效首测读数的 17 组双步题中，四款模型全部选对了第二步。这部分样本还无法区分反馈调整能力。
- **拆开同分与分歧。** [同题配对](https://aftersyy.github.io/embodied-agent-lab/rua/results.html#paired)显示 Kimi 和 DeepSeek 虽然首轮只差两组，但有 26 组分别仅一方通过。任选两款模型可逐张复核。
- **核对证据。** [逐组表](materialsense/data/四模型逐组明细.csv)适合复算通过率和用量。[步骤表](materialsense/data/steps.csv)记录动作参数、公开依据、设备回执和评分。交互附录支持直接播放有运动记录的 1,764 个步骤。

## 02　让代码和视频模型更换同一段真机示范的背景

我用 Codex 编写 Blender 脚本重建场景和回放动作，同时用 WAN 3 编辑视频。两个场景分别检查空间、时间和接触关系。

- **仓储抓瓶。** [三机位对照](https://aftersyy.github.io/embodied-agent-lab/video/warehouse.html#viewer)中，真机和代码每路 115 帧，视频模型每路 120 帧。右腕有 23 帧看不到背景，改成保留真机前景后，代码版相对原片的 RGB 平均绝对差从 64.48 降到 1.82。
- **早餐制作。** [对照 38.10 秒的单目示范](https://aftersyy.github.io/embodied-agent-lab/video/breakfast.html)时，代码换景和 WAN 3 面包店版的台面纹理读数分别变为早期的 0.96 倍和 4.45 倍。右夹爪经过同一检测带时，代码版提前 0.10 秒，面包店版滞后 0.64 秒。
- **修正抓壶动作。** 为夹爪和壶柄[增加握持约束](https://aftersyy.github.io/embodied-agent-lab/video/breakfast.html#grip-f525)后，15 帧的平均转轴投影偏差从 44.8 降至 12.4 像素，仍有 2 帧变差。早餐示范缺少同步关节与力记录，几何拟合不能验证真实夹持力。

以上判断只针对本批题目、模型配置和示范。WAN 3 沿用本次实验的名称，服务端小版本未留档。换景后的训练增益还需在隔离测试集上验证。

## 离线打开与复算

下载[完整仓库](https://github.com/aftersyy/embodied-agent-lab/archive/refs/heads/main.zip)或任一[独立工作包](https://github.com/aftersyy/embodied-agent-lab/releases/tag/v2.0.0)，完整解压后在浏览器打开 `docs/index.html`。本地交互和回放不需要服务器。Python 3.10 及以上版本可在解压目录运行以下命令，无需联网、安装依赖或调用模型。

```bash
python3 tools/verify.py
```

| 下载 | 内容 |
|---|---|
| [materialsense-bench.zip](https://github.com/aftersyy/embodied-agent-lab/releases/download/v2.0.0/materialsense-bench.zip) | 第一题四个页面、40 段同题演示、报告、实验短片、附录、逐步回放、题库、仿真与评分代码、匿名记录 |
| [video-generation.zip](https://github.com/aftersyy/embodied-agent-lab/releases/download/v2.0.0/video-generation.zip) | 第二题四个页面、报告与源稿、七段剪辑对照、报告截图、脚本、提示词、逐帧统计 |
| [step-replays.zip](https://github.com/aftersyy/embodied-agent-lab/releases/download/v2.0.0/step-replays.zip) | 第一题可选的逐步素材，含按内容去重的 1,255 段仿真视频与 1,180 张图像，按步骤表路径组织 |

如需核对附加素材，把 `step-replays.zip` 放在完整仓库或第一题工作包根目录，运行 `python3 tools/verify.py --replays step-replays.zip`。完整仓库中可使用 `python3 tools/verify.py --write` 从数据表更新图表数值。使用 Git 克隆后，在仓库根目录执行 `python3 tools/package.py ../packages` 可从当前提交生成两份独立工作包。

## 公开范围

- 第一题的 Panda 和 Shadow Hand 仿真几何来自 MuJoCo Menagerie，保留[各自许可与来源](materialsense/models/)。公开目录不包含模型服务凭证和网络会话。
- 第二题公开报告截图、剪辑对照、分析代码和派生统计。真机原片、机器人模型、包含模型的场景工程与原始轨迹留在本地。公开表格可独立复算指标，重新渲染和从像素提取测量值需要相应源文件。
