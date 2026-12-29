# MaterialSense-Bench · 机器人主动触觉探索能力评测

[读完整报告（11 页）](../docs/reports/materialsense.pdf) · [在线翻阅 1,320 组记录](https://aftersyy.github.io/embodied-agent-lab/reports/logs.html) · [四分钟实验短片](../docs/media/evidence.mp4) · [逐步数据](data/steps.csv)

本项目在统一 RUA 框架下评测 GPT、Kimi、DeepSeek 和 Qwen 的主动触觉探索能力。模型根据任务目标自行选择动作，控制机械手获取有效读数，并根据反馈调整策略。材料感知与来料质检提供可复核的测量目标和操作约束。

[评测设计](../docs/rua/index.html) · [十项任务](../docs/rua/tasks.html) · [能力对比](../docs/rua/results.html) · [模型分析](../docs/rua/analysis.html)

## 任务演示与评分依据

- 每项选一张工单，提供四款模型的首轮回放。D1–D7 和 D5 专项按原顺序拼接有动作的仿真片段。D9、D10 用仪表动画呈现工位和皮革查询读数。点击单步可查评分与扣分原因，点击完整工单可查未剪辑的调用顺序。每项的演示只用于解释机制，逐项通过数来自全部常规工单。
- 五维雷达的同题口径按两步题首测顺序、单步题选动作、共同选对后的执行、共同首测有效后的反馈调整、常规整单通过计数，分母为 36、18、45、17、270。D5 专项过程视图按各模型实际取得的观测计算。各轴分母不同，不能用多边形面积判定综合能力。
- [演示数据生成](../tools/studies.py)从逐组结果和交互附录重建 40 段回放的步骤索引、各项成绩和 6 对模型的分歧工单。若要重做视频，可在仓库根目录执行 python3 tools/demo_clips.py，需要 FFmpeg、Node.js、Playwright、Chromium 和可用的中文字体。仅浏览与复算不需要这些工具。

## 实验环境与控制条件

1. 用 MuJoCo、Panda 机械臂和 Shadow Hand 建立触觉实验台。操作分为 L1 调用技能、L2 设置参数和 L3 编排短运动序列。模型在工具调用之间接收反馈，连续控制由仿真器完成。
2. 用 RUA（uni-robot-agent 0.2.0）统一任务接口和判分。每局使用独立会话，固定题面、初始工位图、工具与预算。各模型沿自己的操作路径获取读数。前三款模型使用已封存结果，Qwen 按相同协议补测。不同服务的内部分词、推理和调度仍有差异。
3. 基础 D5 给出物性与动作的对应关系。[D5 专项](../docs/rua/index.html#d5)取消动作提示，分别设置 18 组单步题与 36 组两步题。两套题在候选组合与操作说明上也有差异，通过率的变化无法单独归因于提示。
4. 通过 D9 装配与 D10 签样匹配比较固定读数和主动查询。D9 使用仿真工位，D10 回放三块实物皮革的重复测量。样品顺序重排增加了工单数量，实物数量仍为三块。

## 首轮与重试

|模型与配置|基础 120|D5 专项 54|D9 24|D10 72|首轮 / 270|含重试 / 270|
|---|---:|---:|---:|---:|---:|---:|
|GPT-6.3 Astra High|119|50|16|62|247|248|
|Kimi K3.1 Pro High|110|32|24|60|226|234|
|DeepSeek V4.1 Flash 1214 Max|108|32|24|60|224|236|
|Qwen4-Max XHigh|107|32|22|60|221|230|

常规首轮按工单等权。基础任务允许最多三次独立尝试，首次通过即停。另有 12 组单次偏移、12 组屏蔽读数和 36 组缺失签样，每款模型共 330 组。4 款模型合计 1,320 组、1,369 次有效尝试、4,835 条步骤记录。不同任务的样本量和操作限制不同，一次配置下的排名不能直接推广到其他机器人或未测材料。

**阅读样例**　[L3 / G03](https://aftersyy.github.io/embodied-agent-lab/reports/logs.html#logs/632) 限两次检测。先称出 180 g 还剩 E、G、P。先按压能将候选分成两对，硬垫扫纹，软垫称重。GPT 获得硬垫和 10.01 mm 的有效证据。Qwen 规划正确，第二次扫纹脱离或越界。DeepSeek 的 0.829 N 低于标定范围。Kimi 先称重，第二次未能获得有效纹距。

## 独立复核

在仓库根目录运行以下命令，无需模型账户或额外 Python 包。

```bash
python3 tools/verify.py
```

[数据目录](data/)中的逐组表记录首次与最终判定。步骤表保存模型可见信息、动作、公开依据、回执和评分。整局用量会在每一步重复，应从逐组表汇总。帧与短片按内容去重。[下载 step-replays.zip](https://github.com/aftersyy/embodied-agent-lab/releases/download/v3.0.0/step-replays.zip) 后可用以下命令核对每个文件，并将它解压到步骤表所在目录。

```bash
python3 tools/verify.py --replays step-replays.zip
python3 -m zipfile -e step-replays.zip materialsense/data/
```

### 本地仿真与单元测试

原始环境是 macOS、Python 3.12 和 MuJoCo 3.3.7。[requirements.txt](requirements.txt) 记录当时环境。下列测试无需发起模型请求，需安装仿真依赖。在线运行器涉及模型服务、凭证与计费，独立于复核流程。

```bash
cd materialsense
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest materials_v2.test_v2 materials_v4.test_tasks materials_v4.test_leather materials_v3.test_bank
python experiment.py --help
```

|路径|可核对的内容|
|---|---|
|[build_scene.py](build_scene.py)、[bench.py](bench.py)、[models](models/)|装配、力控和几何模型。Panda 与 Shadow Hand 取自 [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie/tree/0b8773ab17a2472e819ac366cd9f73d4df352435)，保留两份 Apache 2.0 许可和版本号|
|[materials_v2](materials_v2/)、[levels](levels/)、[process_score](process_score/)|D1–D7、三级控制与过程判分|
|[d5_goals](d5_goals/)、[d5-bank.json](data/d5-bank.json)|去除动作推荐的 18 题、候选生成和判分，题库答案仅供离线核对|
|[materials_v3](materials_v3/)、[materials_v4](materials_v4/)、[pilot_v4](pilot_v4/)|对照设计、装配与皮革回放。迭代中出现的 D8 演示不计入 330 组|
|[trio](trio/)、[kimi_trial](kimi_trial/)、[qwen_trial](qwen_trial/)|模型接入、隔离检查、补测和汇总脚本|
|[output/benchmark](output/benchmark/)|离线测试依赖的工位图、仿真观测与匿名测量摘要|
|[data/qwen-audit.json](data/qwen-audit.json)|补测归档时的隔离核查摘要，未包含凭证、会话原文或网络报文|

原运行器里还有需要原始封卷目录的历史回归测试和界面模板。公开复核入口为仓库根目录的验证脚本及上列离线测试。网页中的四分钟短片含原理示意和镜头重演，片中部分用量包括重试，网页成本表仅使用常规首轮。
