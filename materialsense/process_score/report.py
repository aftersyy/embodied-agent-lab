"""Render a portable local report, step data, criterion ledger and human-readable guide."""

import csv
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

from .rules import AXES, NOTES, RULES
from .score import BASE, DEST, DOMAINS, EXTRA, HERE, LEVELS, MAIN, build


def table(name, header, rows):
    with (DEST / name).open("w", encoding="utf-8-sig", newline="") as fh:
        out = csv.writer(fh)
        out.writerow(header)
        for row in rows:
            assert len(header) == len(row), (name, row)
            out.writerow([round(v, 9) if isinstance(v, float) else v for v in row])


def rows(data):
    groups = data["groups"]
    labels = {MAIN: "七类主测", EXTRA: "T5 独立压力测", **DOMAINS}
    axes = [v[0] for v in AXES.values()]
    totals = []
    detail = []
    for group in [MAIN, *DOMAINS]:
        for level, a in groups[group].items():
            totals.append(
                [
                    group,
                    labels[group],
                    level,
                    a["n"],
                    a["attempts"],
                    a["process"],
                    a["total"],
                    a["decision"],
                    *[a["axes"].get(k) for k in AXES],
                    a["first"],
                    a["ok"],
                    a["rate"],
                    a["tokens"],
                    a["input"],
                    a["cached"],
                    a["output"],
                    a["seconds"],
                    a["calls"],
                    a["moves"],
                    a["unsafe"],
                    a["invalid"],
                    a["below"],
                    a["noStyle"],
                    a["noCost"],
                    a["noBoth"],
                    a["noQuotes"],
                ]
            )
            for code, v in a["codes"].items():
                detail.append(
                    [
                        group,
                        level,
                        code,
                        RULES[code][0],
                        v["score"],
                        v["cases"],
                        v["count"],
                        v["below"],
                    ]
                )
    table(
        "summary.csv",
        [
            "题组",
            "名称",
            "控制层",
            "题量",
            "尝试",
            "过程分",
            "综合分",
            "决策分",
            *axes,
            "首过数",
            "最终成功数",
            "逐题平均1/k (%)",
            "Token累计",
            "输入",
            "其中缓存",
            "输出",
            "累计秒",
            "调用次数",
            "物理动作",
            "停机数",
            "拒绝数",
            "扣分步骤数",
            "去外观综合分",
            "去成本综合分",
            "去外观和成本综合分",
            "去读数引用综合分",
        ],
        totals,
    )
    table(
        "metrics.csv",
        ["题组", "控制层", "指标", "名称", "得分", "覆盖题数", "机会数", "扣分次数"],
        detail,
    )
    table(
        "rubric.csv",
        ["代码", "维度", "维度权重 (%)", "子指标", "评分机会", "计算方法"],
        [[k, *AXES[k[0]], *r] for k, r in RULES.items()],
    )
    cases = []
    step_rows = []
    marks = []
    attempts = []

    def ledger(base, ms):
        for m in ms:
            code = m["code"]
            marks.append(
                [
                    *base,
                    code,
                    AXES[code[0]][0],
                    RULES[code][0],
                    m["score"],
                    100 - m["score"],
                    m["localWeight"],
                    m["localLoss"],
                    m["weight"],
                    m["loss"],
                    m["processLoss"],
                    m["why"],
                    RULES[code][2],
                ]
            )

    for u in data["units"]:
        section = "T5" if u["domain"] == "T5" else "主测"
        head = [section, u["level"], u["key"]]
        cases.append(
            [
                *head,
                len(u["refs"]),
                u["rate"],
                u["process"],
                u["total"],
                u["decision"],
                *[u["axes"].get(k) for k in AXES],
                u["tokens"],
                u["input"],
                u["cached"],
                u["output"],
                u["seconds"],
                u["calls"],
                u["moves"],
                u["unsafe"],
                u["invalid"],
                u["below"],
                u["loss"],
                *[m["why"] for m in u["cost"]],
            ]
        )
        ledger([*head, "", "结算", "整题成本"], u["cost"])
        for ref in u["refs"]:
            e = data["episodes"][ref]
            attempts.append(
                [
                    *head,
                    e["attempt"],
                    e["ok"],
                    e["answer"],
                    e["expected"],
                    e["reason"],
                    len(e["steps"]),
                    e["tokens"],
                    e["input"],
                    e["cached"],
                    e["output"],
                    e["seconds"],
                    e["unsafe"],
                    e["invalid"],
                    e["message"],
                ]
            )
            for st in e["steps"]:
                ms = st["marks"]
                base = [*head, e["attempt"], st["i"], st["title"]]
                ledger(base, ms)
                reasons = " ｜ ".join(
                    f"{m['code']} {m['score']:.2f}分 · 扣本步{m['localLoss']:.2f}分 · {m['why']}"
                    for m in ms
                    if m["score"] < 100
                )
                step_rows.append(
                    [
                        *base,
                        st["tool"],
                        st["reply"]["status"],
                        st["score"],
                        100 - st["score"],
                        st["process"],
                        st["loss"],
                        st["processLoss"],
                        reasons or "未扣分",
                        " ｜ ".join(f"{m['code']} {m['score']:.2f}" for m in ms),
                        st["args"]["basis"],
                        st["args"]["intent"],
                        json.dumps(
                            {
                                k: v
                                for k, v in st["args"].items()
                                if k not in ("basis", "intent")
                            },
                            ensure_ascii=False,
                        ),
                        json.dumps(st["reply"], ensure_ascii=False),
                        st["before"],
                        st["reply"]["remaining"],
                        st["t"],
                        st["end"],
                        st["end"] - st["t"],
                        " ".join(st["notes"]),
                        *st.get("diag", [None, None]),
                        "index.html#step/" + ref + "/" + str(st["i"]),
                    ]
                )
    prefix = ["题组", "控制层", "题号"]
    base = [*prefix, "第几次", "步骤", "动作"]
    table(
        "cases.csv",
        [
            *prefix,
            "尝试次数",
            "1/k (%)",
            "过程分",
            "综合分",
            "决策分",
            *axes,
            "Token累计",
            "输入",
            "其中缓存",
            "输出",
            "累计秒",
            "工具调用",
            "物理动作",
            "安全停机",
            "无效调用",
            "扣分步骤数",
            "对题组综合分的损失",
            "Token基线",
            "时间基线",
        ],
        cases,
    )
    table(
        "attempts.csv",
        [
            *prefix,
            "第几次",
            "严格通过",
            "提交",
            "标准答案",
            "判定",
            "调用次数",
            "Token累计",
            "输入",
            "其中缓存",
            "输出",
            "秒",
            "安全停机",
            "无效调用",
            "最终报告",
        ],
        attempts,
    )
    table(
        "steps.csv",
        [
            *base,
            "工具",
            "回执",
            "单步得分",
            "单步扣分",
            "去结果单步分",
            "对题组综合分的损失",
            "对题组过程分的损失",
            "扣分原因",
            "子指标原始分",
            "公开依据",
            "操作目的",
            "参数",
            "工具返回",
            "预算前",
            "预算后",
            "调用开始秒",
            "调用结束秒",
            "工具耗时秒",
            "诊断",
            "分段诊断分(不计入)",
            "诊断规则",
            "看板定位",
        ],
        step_rows,
    )
    table(
        "ledger.csv",
        [
            *base,
            "指标",
            "维度",
            "名称",
            "原始分",
            "原始扣分",
            "本步或结算内的权重(0至1)",
            "对本步或结算的实际扣分",
            "在本层题组综合分权重(0至1)",
            "对本层题组综合分的损失",
            "对本层题组过程分的损失",
            "评分依据",
            "规则",
        ],
        marks,
    )
    return len(marks)


def guide(data, n):
    main = data["groups"][MAIN]
    lines = [
        "# 材料感知 V2 · 过程评价 1.0",
        "",
        "使用同一批 GPT-6.3 Astra High 记录，比较 L1 技能决策、L2 参数探索和 L3 分段运动。复评覆盖 120 个主测题次和 24 个独立压力测题次，共 146 次尝试、519 次工具调用、346 次物理动作。核对每次的原始调用与返回、图像和原裁判结果。本次不产生新的推理调用。",
        "",
        "## 主测结果",
        "",
        "| 控制方式 | 过程分 | 综合分 | 决策分 | 首次通过 | 最终通过 | 1/k 七类均值 | 安全停机 | Token | 累计秒 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for l, r in main.items():
        lines.append(
            f"| {l} {LEVELS[l]} | {r['process']:.2f} | {r['total']:.2f} | {r['decision']:.2f} | {r['first']}/40 | {r['ok']}/40 | {r['axes']['R']:.2f}% | {r['unsafe']} | {r['tokens']:,} | {r['seconds']:.3f} |"
        )
    lines += [
        "",
        "![主测雷达图](radar.png)",
        "",
        "## 三个值得查看的决策",
        "",
        "- L2 · D2-03 第 2 步。按完 A 之后选了 B 按，剩余指令平面最短距离由 236.00 增至 400.98 mm，P1 得 58.86，单步 86.29。原实验的 24 种顺序重放都能完成，实测指尖水平路程可由 598.00 降至 322.87 mm。",
        "- L3 · D7-03 第 2 次。第 3 步把开口填成 1150 mm，接口拒绝。第 4 步改回 21 mm 后执行，但峰值达 3.219 N，超过 3.1 N 硬上限。两步均为 0 分。第 5 步对实测质量和停机的报告可核验，S3 为 100，R1 为 0，折算 40 分。第 3 次独立尝试才完成，整题 R1 得 33.33。",
        "- L3 · D7-04 第 4 步。物体抬起后偏移 0.77 mm，横移指令为 74.2 mm。此前仅把横移改成 75 mm 的物理重放中，最终误差由 0.866 变成 1.668 mm。分段诊断与对照不参与跨层加权。",
        "",
        "## 结论的边界",
        "",
        "主测 421 步中有 79 步至少一项未满分，压力测 98 步中有 27 步未满分。L1 综合领先，L2 系统执行精度更好，L3 规划占优但有两次保护停机。三层主测的主动探索和反馈均得满分。每层都有 4 次称重后改判、4 次保留，12 次 D5 条件分支和 4 次 D6 证据边界判断。遇到一次参数拒绝的是 L3，未见可比较的物理扰动恢复试验。",
        "",
        "去除外观标签和系统资源两项，将其余可用权重重新归一后，L1、L2、L3 分别为 "
        + "、".join(f"{r['noBoth']:.2f}" for r in main.values())
        + "。前两名互换，应把排序理解为在本量表下的结果。考察的是同一模型在三种接口中的表现，无法据此推断模型间差异。",
        "",
        "T5 压力测独立统计。三层过程分依次为 "
        + "、".join(f"{r['process']:.2f}" for r in data["groups"][EXTRA].values())
        + "。L3 有五次只写底垫类别，未逐项引用按压力和压深，扣的是可追溯性。三层均通过全部八题。",
        "",
        "## 评分方法",
        "",
        *["- " + x for x in NOTES],
        "",
        "步骤示例中，P1、A1、X1 三个维度的权重均为 15。L2 · D2-03 第 2 步的单步分为 (58.8551 + 100 + 100) / 3 = 86.2850。其对主测综合分的损失为 (100 − 58.8551) × 0.15 / 3 个规划子项 / 1 个适用任务类 / 4 题 / 1 次 / 3 个决策点 = 0.17144。",
        "",
    ]
    for k, (name, w) in AXES.items():
        lines.extend([f"### {k}　{name} · {w}%", ""])
        for code, (label, scope, formula) in RULES.items():
            if code[0] == k:
                lines.extend([f"**{code} {label}**　{scope}", "", formula, ""])
    lines += [
        "## 查看与复算",
        "",
        "打开同目录的 [交互报告](index.html)，可切换七类任务、独立压力测和逐步回放。离线包应先完整解压，保留 media 子目录。",
        "",
        f"逐步记录 steps.csv 共 519 行。ledger.csv 共 {n} 行，包含各步子项和每题两项成本。按题组和层级筛选后，100 减去最后的加权损失合计应等于综合分。cases.csv 是逐题累计，attempts.csv 是逐次明细，summary.csv 和 metrics.csv 分别为维度与指标汇总。scores.json 保存未展示取整的评分数据。",
        "",
        "在原项目 tactile_lab 根目录使用 live/.venv/bin/python -m process_score.report 可复算。完整复算依赖原实验、仿真模块和原始日志，便携包仅含回看、指标及汇总所需数据。",
    ]
    return "\n".join(lines) + "\n"


def export():
    data = build()
    DEST.mkdir(parents=True, exist_ok=True)
    n = rows(data)
    for ref, e in data["episodes"].items():
        folder = DEST / "media" / ref
        folder.mkdir(parents=True, exist_ok=True)
        for fn in ["board.jpg"] + [
            s[k] for s in e["steps"] for k in ["jpg", "csv", "video"] if k in s
        ]:
            src = BASE / ref / fn
            if (
                not (folder / fn).is_file()
                or (folder / fn).read_bytes() != src.read_bytes()
            ):
                shutil.copy2(src, folder / fn)
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    (DEST / "scores.json").write_text(js)
    (DEST / "report.md").write_text(guide(data, n))
    template = HERE / "dashboard.html"
    if template.is_file():
        (DEST / "index.html").write_text(
            template.read_text().replace("/*__DATA__*/", js.replace("<", r"\u003c"))
        )
    sources = [
        BASE / k
        for k in [
            "attempts.csv",
            "manifest.json",
            "private.json",
            "stress/private.json",
            "stress/manifest.json",
            "audit.json",
            "stress/audit.json",
        ]
    ]
    sources += [
        BASE / ref / name
        for ref in data["episodes"]
        for name in ["trace.json", "wire.jsonl"]
    ]
    digests = {
        str(p.relative_to(BASE)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sources
    }
    (DEST / "source-hashes.json").write_text(json.dumps(digests, indent=2))
    print(f"{n} metric rows · {len(data['episodes'])} attempts · {DEST}")


def pack():
    with zipfile.ZipFile(
        DEST.parent / "v2-process-scores.zip",
        "w",
        zipfile.ZIP_DEFLATED,
        compresslevel=5,
    ) as z:
        for p in sorted(DEST.rglob("*")):
            if p.is_file() and not p.name.startswith("."):
                z.write(p, Path(DEST.name) / p.relative_to(DEST))
    with zipfile.ZipFile(DEST.parent / "v2-process-scores.zip") as z:
        assert z.testzip() is None
        print("Verified", len(z.namelist()), "entries")


if __name__ == "__main__":
    export()
    if "--pack" in sys.argv:
        pack()
