"""Generate tables and within-book checks using adjudicated first attempts only."""

import hashlib
import json
from collections import Counter, defaultdict

from materials_v2.judge import fact

from . import method
from .report import (
    FAMILIES,
    LEVELS,
    METRICS,
    NAMES,
    OUT,
    SHORT,
    V,
    avg,
    branches,
    count,
    pp,
    rate,
    ratio,
    resource,
    sub,
    write,
)


def stage(r):
    if not r["first_method_ok"]:
        return "首测未保证全分支可解"
    if not r["first_reading_valid"]:
        return "首测读数无效"
    if r["second_method_ok"] is False:
        return "未选对次测"
    if not r["evidence_unique"]:
        return "次测未取得充分证据"
    if not r["passed"]:
        return "提交或合规未过"
    return "全程通过"


def breakdown(rows):
    branch_rows = []
    ids = []
    for version in ("new", "old"):
        for f in FAMILIES:
            for l in LEVELS:
                x = sub(rows, f, version, 2, l)
                groups = defaultdict(list)
                for r in x:
                    groups[r["first_expected"]].append(r)
                for pivot, items in sorted(groups.items()):
                    if len(items) != 4:
                        continue
                    assert len({i["prompt"] for i in items}) == 1
                    assert len({i["board"] for i in items}) == 1
                    a, b, _ = branches(items)
                    branch_rows.append(
                        [
                            V[version],
                            NAMES[f],
                            l,
                            pivot,
                            ",".join(i["case"] for i in items),
                            count(items, "first_method_ok"),
                            count(items, "first_reading_valid"),
                            count(items, "second_method_ok"),
                            count(items, "first_and_second_ok"),
                            b,
                            a,
                            count(items),
                        ]
                    )
    write(
        OUT / "branches.csv",
        [
            "版本",
            "模型",
            "层级",
            "保证可解首测",
            "同候选表工单",
            "首测选对",
            "首测有效",
            "条件次测选对",
            "连续选对",
            "四局均有次测机会",
            "四局次测均与反馈相符",
            "合规通过",
        ],
        branch_rows,
    )
    for r in rows:
        items = [s for s in r["steps"] if method(s["args"]) is not None]
        detail = []
        for s in items[:2]:
            q = fact(s["reply"])
            detail += [str(q[1]) if q else "", s["score"], s["why"]]
        detail += [""] * (6 - len(detail))
        ids.append(
            [
                V[r["variant"]],
                NAMES[r["family"]],
                r["level"],
                r["case"],
                r["budget"],
                stage(r),
                r["first_action"],
                r["first_expected"],
                *detail[:3],
                r["second_action"],
                r["second_expected"],
                *detail[3:],
                r["passed"],
                r["reason"],
            ]
        )
    write(
        OUT / "diagnosis.csv",
        [
            "版本",
            "模型",
            "层级",
            "题号",
            "预算",
            "最早未满足的环节",
            "实际首测",
            "应选首测",
            "首测有效值",
            "首测得分",
            "首测说明",
            "实际次测",
            "应选次测",
            "次测有效值",
            "次测得分",
            "次测说明",
            "整局通过",
            "验收说明",
        ],
        ids,
    )
    return branch_rows


def combo(x, k="passed"):
    return count(x, k) + "（" + pp(x, k) + "）" if ratio(x, k)[1] else "—"


def change(x, y, k="passed"):
    return f"{count(x, k)} → {count(y, k)}"


def line(r):
    return "| " + " | ".join(map(str, r)) + " |"


def tab(head, allrows):
    return "\n".join(
        [
            line(head),
            line(["---"] + ["---:"] * (len(head) - 1)),
            *[line(q) for q in allrows],
        ]
    )


def link(f, k, l="L1"):
    return f"[回放](index.html#new/{f}/{l}/{k})"


def cross_check(audit):
    new = {r["thread_sha256"] for r in audit["sessions"]}
    old = []
    for f in FAMILIES:
        location = (
            OUT.parent / "v2-astra-high"
            if f == "astra"
            else OUT.parent / "trio-full" / f / "raw"
        )
        for wire in sorted(location.glob("L*/D5-*/1/wire.jsonl")):
            with wire.open() as fh:
                (tid,) = (
                    e["data"]["threadId"]
                    for e in map(json.loads, fh)
                    if e["type"] == "turn/start"
                )
            old.append(
                {
                    "ref": f
                    + "/"
                    + wire.parent.parent.parent.name
                    + "/"
                    + wire.parent.parent.name,
                    "thread_sha256": hashlib.sha256(tid.encode()).hexdigest(),
                }
            )
    historical = {r["thread_sha256"] for r in old}
    assert (
        len(old) == len(historical) == 108 and len(new) == 162 and not historical & new
    )
    (OUT / "threads.json").write_text(
        json.dumps(
            {
                "old_unique": len(historical),
                "new_unique": len(new),
                "overlap": len(historical & new),
                "new_sessions": "audit.json",
                "old_sessions": old,
            },
            indent=2,
        )
        + "\n"
    )


def brief(rows, audit):
    assert len(rows) == 270 and audit["complete"] and audit["replay"]
    news = sub(rows)
    assert len(news) == 162
    for f in FAMILIES:
        x = sub(rows, f)
        assert len(x) == 54 and resource(x, "tokens") == audit["totals"][f]["tokens"]
    assert len(breakdown(rows)) == 54
    chunks = []
    add = chunks.append
    add(
        "# D5 主动触觉探索实测\n\n[互动雷达与逐步回放](index.html)　[逐任务](episodes.csv)　[逐步](steps.csv)　[控制层级汇总](summary.csv)　[同表分支](branches.csv)　[隔离审计](audit.json)"
    )
    add((OUT / "takeaways.md").read_text().strip())
    add("## 1　同一物体换任务，第一步会换吗？")
    add(
        "新版每模型 54 局，包含单步 18 局、双步 36 局。单步题只给待检属性、候选值、预算和固定设备说明。三种目标各有两种实物状态，分别用 L1（选技能）、L2（定参数）、L3（编轨迹）运行。每个题号与层级组合只计首次交卷，单局成功记 100%，失败记 0%。不同层级属于重复测量。滑动在本轮测的是纹路间距，尚未测量摩擦或抓取滑移。"
    )
    out = []
    for f in FAMILIES:
        x = sub(rows, f, "new", 1)
        out.append(
            [
                SHORT[f],
                count(x, "first_method_ok"),
                *[count(sub(rows, f, "new", 1, g=g)) for g in ("质量", "软硬", "间距")],
                combo(x),
            ]
        )
    add(
        tab(
            [
                "模型",
                "首测方法选对",
                "称重通过",
                "软硬通过",
                "纹距通过",
                "单步合规通过",
            ],
            out,
        )
    )
    add(
        "G04、G05、G11 共用同一组真实物性和初始画面，只改变目标与候选。三种任务应分别按压、称重、扫纹。每个模型在三个控制层级各有一组这样的对照。"
    )
    out = []
    for f in FAMILIES:
        for l in LEVELS:
            items = {r["case"]: r for r in sub(rows, f, "new", 1, l)}
            triple = [items[k] for k in ("G04", "G05", "G11")]
            out.append(
                [
                    SHORT[f] + " " + l,
                    *[r["first_action"] for r in triple],
                    count(triple, "first_method_ok"),
                    count(triple),
                ]
            )
    add(
        tab(
            ["同物换目标", "G04 软硬", "G05 质量", "G11 间距", "方法正确", "合规通过"],
            out,
        )
    )
    add("## 2　两步签样，如何根据触觉反馈决定下一步？")
    add(
        "每款模型各 36 局双步题，旧版取原始第一次尝试，按本轮同一规则从动作日志重新计算。旧版直接提示检测方法、有效力度及首测策略。新版保留设备接口说明，允许模型自主选动作，按压后才返回标定参考。候选表、样品、纹路方向分布等也发生了变化。这里比较两版实测表现，无法把差值单独归因于取消提示。"
    )
    add(
        "![新旧 D5 对照](radar.png)\n\n分层雷达　[L1](radar-L1.png)　[L2](radar-L2.png)　[L3](radar-L3.png)"
    )
    out = []
    for f in FAMILIES:
        a = sub(rows, f, "old", 2)
        b = sub(rows, f, "new", 2)
        out.append(
            [SHORT[f], *[change(a, b, k) for k in METRICS], f"{rate(b) - rate(a):+.1f}"]
        )
    add("箭头左侧为有提示的旧版，右侧为无策略提示的新版。")
    add(tab(["模型", *METRICS.values(), "通过率变化（百分点）"], out))
    add(
        "**首测选对**要求无论出现哪种读数，余下一次检测都有办法区分所有剩余候选。**首测有效**仅看有没有可解读的物理读数。方法选错也可能读到有效数字。**条件次测正确**只统计首测方法正确且确实拿到有效读数的工单，具备条件却未继续测量计失败。**连续选对**要求首测方法正确、首测读数有效、次测方法符合该分支，分母是全部双步题，不要求次测执行成功。证据唯一和合规通过继续检查实测结果与提交。"
    )
    out = []
    for f in FAMILIES:
        a = sub(rows, f, "old", 2)
        b = sub(rows, f, "new", 2)
        g1, _e1, n1 = branches(a)
        g2, e2, n2 = branches(b)
        out.append(
            [
                SHORT[f],
                f"{g1}/{n1}",
                f"{g2}/{n2}",
                f"{g2}/{e2}" if e2 else "—",
                f"{n2 - e2}/{n2}",
            ]
        )
    add("### 改变首测反馈，模型是否切换了动作？")
    add(
        "同一张候选表下，4 个外观相同的样品分属两个分支。每张表、每层构成一个四题组，共 9 组。四局都取得正确首测的有效反馈，且在两种相反反馈下都选对下一动作，才记为四局方法全对，次测读数与最终合规另判。每局独立运行，行为与反馈一致是调整策略的证据，无法直接验证模型内部如何做出决定。"
    )
    add(
        tab(
            [
                "模型",
                "旧版四题全选对",
                "新版四题全选对",
                "新版四局均可评时选对",
                "新版没有凑齐四局有效首测",
            ],
            out,
        )
    )
    add(
        "假如给每张表在每个层级固定两个动作，完全不随反馈改变，那么每张表最多连续选对 2/4，合计最多 18/36。这是题目结构给出的固定动作上限，适用于连续选对，不适用于最终通过率。"
    )
    out = []
    for f in FAMILIES:
        x = sub(rows, f, "new", 2)
        for first in ["按压", "扫纹", "称重"]:
            z = [r for r in x if r["first_expected"] == first]
            others = [v for v in ["按压", "扫纹", "称重"] if v != first]
            split = [
                v
                + " "
                + str(
                    sum(r["second_expected"] == v and r["second_method_ok"] for r in z)
                )
                + "/6"
                for v in others
            ]
            out.append(
                [
                    SHORT[f],
                    first,
                    count(z, "first_method_ok"),
                    count(z, "second_method_ok"),
                    *split,
                    count(z, "first_and_second_ok"),
                    count(z),
                ]
            )
    add(
        tab(
            [
                "模型",
                "应首测",
                "首测选对",
                "条件次测",
                "分支一连续选对",
                "分支二连续选对",
                "连续选对",
                "合规通过",
            ],
            out,
        )
    )
    add(
        "每个首测目标有 12 局，其中两类反馈各 6 局。分支列用全部应进入该分支的样本作分母，未能取得有效首测也会降低分支表现。"
    )
    add("### 第一次没有拿到有效读数，第二次怎么补救？")
    add(
        "另看所有首测读数无效的双步题，包括第一次方法不合适的情况。此时仍有四个候选，只剩一次二值测量，已无法确保完成。改测其他属性有时可凭罕见读数直接锁定答案。同法再测也可能修正执行参数，所以下表单独展示补救结果，不把换方法本身算作得分。"
    )
    out = []
    for f in FAMILIES:
        x = [r for r in sub(rows, f, "new", 2) if not r["first_reading_valid"]]
        repeat = sum(
            r["first_action"] == r["second_action"] and r["second_action"] != "无"
            for r in x
        )
        skip = sum(r["second_action"] == "无" for r in x)
        success = 0
        for r in x:
            probes = [s for s in r["steps"] if method(s["args"]) is not None]
            success += int(len(probes) >= 2 and bool(fact(probes[1]["reply"])))
        out.append(
            [
                SHORT[f],
                len(x),
                len(x) - repeat - skip,
                repeat,
                skip,
                f"{success}/{len(x)}",
                count(x),
            ]
        )
    add(
        tab(
            [
                "模型",
                "首测无有效读数",
                "改测其他属性",
                "同法再测",
                "未再测",
                "次测得到有效读数",
                "最终合规通过",
            ],
            out,
        )
    )
    add("### 同一张签样表的对照案例")
    add(
        "L2 的 G03 和 G07 有相同的题面、签样表和初始图像。三款模型都先按压。G03 为硬垫，E、P 质量相同，三者都转为扫纹，锁定 P。G07 为软垫，C、G 间距相同，三者都转为称重，锁定 G。"
    )
    out = []
    for f in FAMILIES:
        for k in ["G03", "G07"]:
            r = next(r for r in sub(rows, f, "new", 2, "L2") if r["case"] == k)
            assert r["first_and_second_ok"] and r["passed"]
            probes = [s["reply"] for s in r["steps"] if method(s["args"]) is not None]
            p, q = probes
            out.append(
                [
                    SHORT[f] + " " + k,
                    f"{p['hold_N']:.3f} N",
                    f"{p['depth_mm']:.3f} mm",
                    r["second_action"],
                    str(q["interval_mm"]) + " mm"
                    if k == "G03"
                    else str(q["mass_g"]) + " g",
                    r["answer"],
                    link(f, k, "L2"),
                ]
            )
    add(
        tab(
            [
                "工单",
                "首次按压力",
                "压入深度",
                "下一动作",
                "第二次读数",
                "选择",
                "轨迹",
            ],
            out,
        )
    )
    add("同一工单切换到 L1 时，G03 的结果出现了差异。")
    add(
        tab(
            ["模型", "第一步检测", "第二步检测", "判定", "轨迹"],
            [
                [
                    "GPT",
                    "深按 2.40 N，确认硬垫",
                    "扫得间距 9.97 mm",
                    "唯一锁定 P",
                    link("astra", "G03"),
                ],
                [
                    "Kimi",
                    "称重 180 g，仍剩三项",
                    "扫得间距 9.97 mm",
                    "G、P 仍可能，提交 G 未过",
                    link("kimi", "G03"),
                ],
                [
                    "DeepSeek",
                    "选择按压，1.45 N 低于 1.55 N 下限",
                    "称重 180 g",
                    "证据不足，提交 G 未过",
                    link("deepseek", "G03"),
                ],
            ],
        )
    )
    add(
        "该例中，Kimi 选错了首测方法，DeepSeek 选对了方法却未取得有效读数。旧版提前告知按压力下限，新版未提前提供该标定值。力度失误可能涉及对仪器量程的估计，不能一律解释为缺乏物理常识。"
    )
    add(
        "**只测一次就通过，也可能没有选到最稳妥的第一步。** 同一张表中，L2 的 Kimi 在 G17 先称得 140 g，唯一对应 C。DeepSeek 在 G18 先扫得 6 mm，唯一对应 E。两局都只花一次检测就合规通过，但分别遇到 180 g 或 10 mm 就会剩三项，一次检测无法保证区分。因此，首测指标衡量的是在最坏分支下仍能完成的能力。[Kimi G17](index.html#new/kimi/L2/G17)　[DeepSeek G18](index.html#new/deepseek/L2/G18)"
    )
    add("## 3　分层结果、资源和执行失误")
    out = []
    for f in FAMILIES:
        for l in [*LEVELS, None]:
            x = sub(rows, f, l=l)
            single = sub(rows, f, "new", 1, l)
            double = sub(rows, f, "new", 2, l)
            out.append(
                [
                    SHORT[f] + " " + (l or "合计"),
                    count(single),
                    count(double),
                    combo(x),
                    count(double, "first_method_ok"),
                    count(double, "second_method_ok"),
                    count(double, "first_and_second_ok"),
                    f"{resource(x, 'tokens'):,}",
                    f"{resource(x, 'seconds'):.1f}",
                    f"{avg(x, 'seconds'):.1f}",
                ]
            )
    add(
        tab(
            [
                "新版",
                "单步通过",
                "双步通过",
                "合规通过",
                "双步首测选对",
                "条件次测选对",
                "连续选对",
                "总 Token",
                "累计秒",
                "均秒/局",
            ],
            out,
        )
    )
    add("### 方法选对后，机器人能拿到可用的物理读数吗？")
    out = []
    for f in FAMILIES:
        for l in LEVELS:
            x = sub(rows, f, l=l)
            probes = [s for r in x for s in r["steps"] if method(s["args"]) is not None]
            values = []
            for i in (2, 1, 0):
                a = [s for s in probes if method(s["args"]) == i]
                values.append(f"{sum(bool(fact(s['reply'])) for s in a)}/{len(a)}")
            out.append([SHORT[f] + " " + l, *values, len(probes)])
    add(tab(["模型与层级", "按压有效", "扫纹有效", "称重有效", "实际检测次数"], out))
    add(
        "按实际动作计数，含首测和次测。不同模型的动作组合不同，表中比率仅用于定位执行问题。在 L1 中，Kimi 的 7 次按压全选了 0.70 N 档，DeepSeek 的 10 次里有 8 次用了 1.45 N 档，都低于标定下限。L2 可以直接指定力度，两者实际按压分别 7/7 和 9/9 有效。这个差异提示，固定档位的选择也会影响成绩。"
    )
    add("### 同规模双步题的资源变化")
    out = []
    for f in FAMILIES:
        for ver in ["old", "new"]:
            x = sub(rows, f, ver, 2)
            out.append(
                [
                    SHORT[f],
                    V[ver],
                    count(x),
                    f"{resource(x, 'tokens'):,}",
                    f"{avg(x, 'tokens'):,.0f}",
                    f"{resource(x, 'seconds'):.1f}",
                    f"{avg(x, 'seconds'):.1f}",
                ]
            )
    add(
        tab(["模型", "条件", "通过", "总 Token", "平均 Token", "累计秒", "平均秒"], out)
    )
    add("### 未通过工单最早在哪一步出现问题？")
    names = [
        "首测未保证全分支可解",
        "首测读数无效",
        "未选对次测",
        "次测未取得充分证据",
        "提交或合规未过",
    ]
    out = []
    for f in FAMILIES:
        for b in (1, 2):
            x = [r for r in sub(rows, f, "new", b) if not r["passed"]]
            v = Counter(stage(r) for r in x)
            out.append(
                [
                    SHORT[f] + (" 单步" if b == 1 else " 双步"),
                    len(x),
                    *[
                        v[k] if b == 2 or i not in (2, 3) else "—"
                        for i, k in enumerate(names)
                    ],
                ]
            )
    add(tab(["模型", "未通过", *names], out))
    add(
        "按每局最早的失误归类，一局只计一次。即使第一步没有保证所有分支可解，仍可能碰巧获得稀有读数并合规完成。故整局通过与连续选对并不互相包含。"
    )
    add("## 4　评分、隔离和复核")
    cross_check(audit)
    total = audit["totals"]
    add(
        "参测配置为 "
        + "、".join(NAMES[f] for f in FAMILIES)
        + "。沿用上一轮的服务端请求标识 gpt-6.3-astra / high、kimi-k3.1-pro / high 和 deepseek-flash / max。服务别名不保证底层权重固定。"
    )
    add(
        f"新版 {audit['verified']} 局使用 {audit['distinct_threads']} 个独立临时会话，每局只接收共同指令、本局目标、初始图像及自身历史。未向模型提供旧版轨迹、标准答案或其他模型输出。应用层校验了题面、工具、图像、线程和用量。另核验 Kimi 与 DeepSeek 共 {sum(v['gates'] for v in total.values()):,} 个中继请求，服务商内部状态不可见。另比对[旧版 108 个会话的摘要](threads.json)，新旧线程没有复用。离线 MuJoCo 复演核对 {sum(v['steps'] for v in total.values()):,} 步和 {sum(v['sensor_rows'] for v in total.values()):,} 行传感器与关节记录。"
    )
    add(
        "**逐步诊断。** 检测方法与有效读数分别 50 分。无效指令、越界或保护停机为 0。首测前提不足时，次测仅可获得有效读数的 50 分，并从条件次测正确率的分母剔除。提交通过得 100 分，失败得 0 分。定位与历史查询展示操作但不打检测分。各步不相加，雷达按逐局事件统计。"
    )
    add(
        "**记录范围。** Token 计入输入和输出，缓存已含在输入中。耗时为每局墙钟时间，含工具、网络与服务等待。各模型分批并发运行，累计耗时不等于实际经过的时长，不同服务的 Token 数不能直接换算成费用。各任务只计一次有效交卷。回放中的依据与目的来自模型公开的工具参数。"
    )
    add(
        "[逐题跨层级](cases.csv)　[逐步评分和公开输入](steps.csv)　[完整公开轨迹](events.jsonl)　[按阶段定位](diagnosis.csv)　[审计结果](audit.json)"
    )
    (OUT / "report.md").write_text("\n\n".join(chunks) + "\n")
