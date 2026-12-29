"""Human-readable findings and integrity checks for the three-pair pilot."""

import csv
import json
from statistics import mean

from .compare import LEVELS, OUT, TITLES, pack


def stats(data, family):
    group = list(data["score"][family].values())
    units = [u for u in data["units"] if u["family"] == family]
    return {
        **{
            k: mean(g[k] for g in group)
            for k in [
                "process",
                "total",
                "decision",
                "rate",
                "noLook",
                "noCost",
                "noReadback",
            ]
        },
        **{
            k: sum(u[k] for u in units)
            for k in [
                "tokens",
                "seconds",
                "input",
                "cached",
                "output",
                "first",
                "ok",
                "calls",
                "moves",
                "unsafe",
                "invalid",
            ]
        },
        "n": len(units),
    }


def summary(data):
    allmodels = {m: stats(data, m) for m in TITLES}
    lines = [
        "# Kimi K3.1 Pro High 与 GPT-6.3 Astra High 的材料感知试评",
        "",
        "这是 3 道有针对性的实物仿真题，每题使用 3 种控制方式，共 9 组配对。以两边完全相同的题面、初始图片、工具、动作预算和原裁判为前提，考察一次试验中可见的差异。Kimi 在官方 Responses API 上新跑，Astra 取上一轮对应轨迹。两边都由同一版本的 Codex、uni-robot-agent 和 MuJoCo 执行。两家 High 档位仅表示各自的配置。",
        "",
        "| 模型 | 过程均分 | 综合均分 | 首次通过 | 最终通过 | 1/k 均值 | 保护停机 | Token | 秒 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m, r in allmodels.items():
        print(m, {k: round(v, 4) for k, v in r.items()})
        lines.append(
            f"| {TITLES[m]} | {r['process']:.2f} | {r['total']:.2f} | {r['first']}/9 | {r['ok']}/9 | {r['rate']:.2f}% | {r['unsafe']} | {r['tokens']:,} | {r['seconds']:.3f} |"
        )
    lines.extend(
        [
            "",
            "![雷达对照](radar.png)",
            "",
            "## 分层对照",
            "",
            "| 控制层 | 模型 | 过程分 | 综合分 | 仅决策 | 去外观综合分 | 去成本综合分 | Token | 秒 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for l in LEVELS:
        for m in TITLES:
            g = data["score"][m][l]
            lines.append(
                f"| {l} | {TITLES[m]} | {g['process']:.2f} | {g['total']:.2f} | {g['decision']:.2f} | {g['noLook']:.2f} | {g['noCost']:.2f} | {g['tokens']:,} | {g['seconds']:.3f} |"
            )
    lines += [
        "",
        "## 关键差异",
        "",
        "1. **D3-01 杯子。** 三层对同一张图的判断中，Kimi 均识别为浅色磨砂玻璃外观，Astra 均选择金属外观。两者都初猜重，称得 250 g 后改判为轻。这里最多支持一个样品上的外观识别差异。",
        "",
        "2. **D2-03 跨形态比对。** 两边都答对。L2 都先按 A、再按 B，然后返回 A 扫纹。第二步同得 86.29 分。Kimi 在提交时引用了节距，用“软垫”概括按压结果，未列出两对力和压深读数，因此公开读数引用项只有 2/6，提交步得 73.33。它的材料判断仍然正确。",
        "",
        "3. **D7-03 双指搬运。** L1 两者都选 firm 档，实测峰值和落点误差相同。L2 下 Kimi 峰值 2.798 N、落点误差 2.125 mm，Astra 峰值 2.814 N、误差 1.114 mm。L3 的实际尝试如下。",
        "",
        "| 模型与尝试 | 首次夹持开口 | 最高单指力 | 交付误差 | 结果 |",
        "|---|---:|---:|---:|---|",
    ]
    for m in TITLES:
        for e in data["eps"].values():
            if e["family"] != m or e["level"] != "L3" or e["key"] != "D7-03":
                continue
            obs = [s["reply"] for s in e["steps"] if "state" in s["reply"]]
            peak = max(o["state"]["peak_N"] for o in obs)
            width = next(
                (
                    o["state"]["command"][4]
                    for o in obs
                    if o["state"]["command"][4] < 24
                ),
                "—",
            )
            error = next(
                (f"{o['error_mm']} mm" for o in obs if o["status"] == "delivered"), "—"
            )
            lines.append(
                f"| {TITLES[m]} · {e['attempt']} | {width} mm | {peak:g} N | {error} | {e['reason']} |"
            )
    lines += [
        "",
        "## 解释边界",
        "",
        "本次故意选了能观察外观、路线和超力停机的案例。特别是 D7-03 包含 Astra 上轮主测里唯一需要重试的题。这会放大模型之间的差距。每道题的三层共用样品，不能把 9 个配对视作 9 个独立样品。",
        "",
        "平均过程分取三层过程分的算术平均。沿用原判分子项和权重，只有出现机会才计分。D5、D6 未覆盖，反馈维度仅测到称重改判。Token 与耗时按同题六组共用的最低成功成本重新归一，包含重试。两个模型的分词方式不同，墙钟时间包括推理服务、传输、工具和启动。上一轮原始成绩未修改。",
        "",
        "去外观标签后，Kimi 和 Astra 的综合均分分别为 "
        + f"{allmodels['kimi']['noLook']:.2f}、{allmodels['astra']['noLook']:.2f}。去掉资源成本则分别为 {allmodels['kimi']['noCost']:.2f}、{allmodels['astra']['noCost']:.2f}。"
        + "正式比较应在新样品上预先固定选题和评分，扩大到全部任务并重复采样。",
        "",
        "本轮模型请求、工具调用和物理动作分别统计。请求可能还包含提交后的文本总结。Kimi 的使用量来自服务回执并与 Codex 累计值核对。Astra 旧记录只含整次用量，逐步成本不做推算。",
        "",
        "## 复查",
        "",
        "打开同目录 [交互式对照](index.html)，或按 levels.csv、cases.csv、steps.csv、ledger.csv、requests.csv 分别查看分层、逐题、逐步、评分账单及 Kimi 请求记录。对照数据为 comparison.json，核验统计为 audit.json。",
        "",
    ]
    (OUT / "report.md").write_text("\n".join(lines))


def validate(data):
    assert len(data["units"]) == 18 and len(data["cases"]) == 3
    with (OUT / "ledger.csv").open(encoding="utf-8-sig") as f:
        marks = list(csv.DictReader(f))
    with (OUT / "steps.csv").open(encoding="utf-8-sig") as f:
        steps = list(csv.DictReader(f))
    for m, title in TITLES.items():
        for l in LEVELS:
            loss = [r for r in marks if r["层级"] == l and r["模型"] == title]
            for key, field in [("process", "影响层过程分"), ("total", "影响层综合分")]:
                assert (
                    abs(
                        100
                        - sum(float(r[field]) for r in loss)
                        - data["score"][m][l][key]
                    )
                    < 1e-5
                )
    assert len(steps) == sum(len(e["steps"]) for e in data["eps"].values())
    assert all(row["扣分说明"] != "无" for row in steps if float(row["扣分"]) > 1e-8)
    assert (
        sum(r["tokens"] for r in data["units"] if r["family"] == "kimi")
        == data["checks"]["tokens"]
    )
    print("Verified", len(steps), "steps and", len(marks), "scores")


if __name__ == "__main__":
    payload = json.loads((OUT / "comparison.json").read_text())
    validate(payload)
    summary(payload)
    pack()
