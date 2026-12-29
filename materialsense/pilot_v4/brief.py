"""Write the task-level, audited result tables for the local report."""

import json
from datetime import datetime, timedelta

from .report import FAMS, LABELS, MODES, NAMES, OUT, TITLES, write


def make():
    data = json.loads((OUT / "results.json").read_text())
    rows = data["rows"]
    assert len(rows) == 468
    stats = {(r["family"], r["task"], r["mode"]): r for r in data["summary"]}
    count = sum(len(r["steps"]) for r in rows)
    secs = [datetime.fromisoformat(r["started"]) for r in rows]
    dur = (
        max(a + timedelta(seconds=r["cost"]["seconds"]) for a, r in zip(secs, rows))
        - min(secs)
    ).total_seconds()
    lines = [
        "# MaterialSense V4 试跑结果",
        "",
        "[交互雷达与逐步回放](index.html) · [工单 V4-0079](index.html#V4-0079) · [过程评分](评分说明.md) · [审计结果](audit.json)",
        "",
        f"三模型各 156 局，合计 468 局、{count:,} 次工具动作。首个有效会话至最后一局交付共 {dur / 60:.1f} 分钟，包含三组并行和局间等待。每个完成局对应一个独立的 Codex 临时线程。以公开输入、动作、回执和原裁判独立重演核验。",
        "",
        "![D9、D10 同题雷达](radar.png)",
        "",
        "## 成功率与开销",
        "",
        "每格为合规通过局数和比例。A 和 B 分别表示给定测量与主动检测。正常条件取 A+B，全条件另含干预与信息缺失对照。用量和累计时间覆盖对应任务所有条件。",
        "",
        "| 模型 | 任务 | 正常条件 | 全条件 | 总 token | 累计分钟 | 均秒/局 | P95 秒 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]

    def show(s):
        return f"{s['success']}/{s['n']} · {100 * s['success'] / s['n']:.1f}%"

    for task in MODES:
        for f in FAMS:
            s = stats[f, task, "ALL"]
            lines.append(
                f"| {NAMES[f]} | {TITLES[task]} | {show(stats[f, task, 'MAIN'])} | {show(s)} | {s['tokens']:,} | {s['seconds'] / 60:.2f} | {s['mean_seconds']:.2f} | {s['p95']:.2f} |"
            )
    lines.extend(
        ["", "| 任务 | 条件 | GPT | Kimi | DeepSeek |", "|---|---|---:|---:|---:|"]
    )
    for task, modes in MODES.items():
        for m in modes:
            lines.append(
                f"| {TITLES[task]} | {LABELS[m]} | "
                + " | ".join(show(stats[f, task, m]) for f in FAMS)
                + " |"
            )
    lines.extend(
        [
            "",
            "## 查阅说明",
            "",
            "D9 通过要求处置正确、安装达标、试压不越界且操作合法。转人工按未自主交付计。D10 核对实物身份并检查操作约束。重复换位共享同一批材料，不能把 36 种组合解释成 36 件不同实物。",
            "",
            "[汇总表](summary.csv) 可按条件查看输入、输出、缓存、总 token 和耗时。[逐局](episodes.csv) 与 [逐步](steps.csv) 用 family 和 slot 关联。逐步操作合规有分值，缺少可靠判据的判断质量留空。雷达面积不计总分。P95 和累计耗时含排队、网络和 SDK，不表示真实机械臂的动作时长。",
            "",
            "各线程仅收到统一指令、当局工单与自身回执。D9 增加工位图片，D10 只给匿名记录。Kimi 和 DeepSeek 校验中继请求，GPT 使用已有 Codex 登录，能核验应用层配置、事件及用量。服务内部不可见。DeepSeek 沿用 [官方模型表](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 的 deepseek-flash 别名并请求 max。",
            "",
        ]
    )
    lines[lines.index("## 查阅说明") : lines.index("## 查阅说明")] = [
        "## 哪些差异值得回看",
        "",
        "**D9 的正常条件下，Kimi 和 DeepSeek 并列通过 24 局。** GPT 有 8 局转交人工，固定读数 5 局、主动取证 3 局，均为需要装配的工件。主动组有 3 局只复测同一档，即使确认重复读数相同，也仍缺另一档载荷来估计斜率。转交人工能规避不确定的安装，本任务按自主交付率评价，因此未通过。偏移条件换用独立线程，GPT 反而 12 局均通过，单次试跑不足以把这一差距归因于仪器偏差。",
        "",
        "**D9 的偏移条件下，三家均实现 12/12 的处置和压装达标。** 其中 6 局真正触发偏移。GPT 和 DeepSeek 各有 6 局合规，Kimi 只有 3 局。Kimi 在 V4-0079、0092、0118 的第 4 步用 2.20 N 复核，检测压深为 1.529、1.523、1.508 mm，均超过 1.50 mm。例见 [V4-0079](index.html#V4-0079)，三方最终装配分别为 1.721、1.719、1.721 mm，均在容差内。逐步判分能识别终态掩盖的风险。",
        "",
        "**D10 主动取证中，三家每次都读满 6 项。** 对比同一工单的固定读数，GPT 有 3 局从失败转成功，另 1 局从成功转失败，净多 2 局。Kimi 和 DeepSeek 各自 36 局的成败均未改变。无签样组分别猜中 12、13、15 局，这让 DeepSeek 在全条件汇总中排到最前，不能据此判断它更善于识别材料。",
        "",
        "**下一轮宜先收紧 D10 的查询预算。** 同题的[离线规则参照](d10-reference.csv)中，只查三块样片的 Y 向读数并取最近者，就以 108 次查询命中 30/36。读取全部 216 项、按两方向绝对差之和选择最近样片，也命中 30/36。该参照用于解释这批数据，不是独立验证集上的结论。下轮可将 2、3、4、6 次查询分别设为上限，加入 X 和 Y 方向区分力相反的未见样片，比较预算与准确率曲线。D9 可增加容易混淆的安全载荷边界，并在偏移与正常条件做多次配对重复。",
        "",
    ]
    extra = data["interruptions"]
    lines.append(
        f"完成局共计 {sum(r['cost']['tokens'] for r in rows):,} token。[中断记录](interruptions.csv) 另列 {len(extra)} 次交卷前中断，已有回执至少 {sum(e['known_tokens'] for e in extra):,} token。无回执部分无法计量。补跑使用新会话，所有有效交卷只计一次。"
    )
    write("结论.md", "\n".join(lines) + "\n")


if __name__ == "__main__":
    make()
