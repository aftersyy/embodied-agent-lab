"""Write a human-readable summary strictly from verified complete arms."""

from collections import Counter

from .breakdown import overview
from .plan import NAMES, OUTPUT, run


def render(data):
    labels = data["families"]
    av = data["averages"]
    keys = sorted(labels, key=lambda key: -av[key]["process"])
    missing = [n for f, n in NAMES.items() if f not in keys]
    full = data["complete"]
    head = (
        "三模型同题对比"
        if full
        else ("已核验模型对照" if len(keys) > 1 else "GPT 历史基线")
    )
    lines = [
        "# 材料感知与主动探索 · " + head,
        "",
        "[交互看板](index.html)　[八维雷达](radar.png)　[按任务类查看](tasks.png)　[放大失分](radar-loss.png)　[逐步扣分明细](steps.csv)",
        "",
    ]
    if missing:
        lines += [
            "**未纳入本报告的模型为 "
            + "、".join(missing)
            + "。** 只显示已完成且通过核验的模型。缺失记录不记零分，暂不发布三模型排名。",
            "",
        ]
    else:
        lines += [
            "按三层平均过程分排列为 "
            + "、".join(f"{labels[f]}（{av[f]['process']:.2f}）" for f in keys)
            + "。同题下三种控制方式属于重复测量。每组成功即止，差距只代表本轮固定题库和服务条件。",
            "",
        ]
    lines += [
        "每个模型覆盖 40 道题、3 个控制层、120 组主测。D1–D7 各有 4、4、8、4、12、4、4 题。每组最多独立尝试 3 次，首次通过即停止。T5 压力测单独封存。",
        "",
        "| 模型 | 层级 | 过程分 | 综合分 | 仅决策 | 不计成本过程分 | 首过 | 最终通过 | 逐题 1/k | 停机 | Token | 累计秒 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for f in keys:
        for l, q in [("三层", av[f]), *data["score"][f].items()]:
            lines.append(
                f"| {labels[f]} | {l} | {q['process']:.2f} | {q['total']:.2f} | {q['decision']:.2f} | {q['noCostProcess']:.2f} | {q['first']}/{q['n']} | {q['ok']}/{q['n']} | {q['rate']:.2f}% | {q['unsafe']} | {q['tokens']:,} | {q['seconds']:,.3f} |"
            )
    lines += [
        "",
        "![得分雷达](radar.png)",
        *overview(data),
        "",
        "## 扣分主要来自哪些步骤",
        "",
    ]
    for f in keys:
        unit = [u for u in data["units"] if u["family"] == f]
        charges = Counter()
        evidence = []
        for u in unit:
            for m in u["cost"]:
                charges[m["code"]] += m["processLoss"] / 3
            for ref in u["refs"]:
                e = data["eps"][ref]
                for step in e["steps"]:
                    for m in step["marks"]:
                        charges[m["code"]] += m["processLoss"] / 3
                        if m["localLoss"] > 0:
                            evidence.append(
                                (m["processLoss"], m["localLoss"], ref, step, m)
                            )
        assert abs(sum(charges.values()) + av[f]["process"] - 100) < 1e-6
        biggest = "、".join(
            f"{data['rules'][c][0]} {v:.3f} 分"
            for c, v in charges.most_common(3)
            if v > 1e-6
        )
        lines += [
            "### " + labels[f],
            "",
            ("按对三层平均过程分的影响计，主要损失为" + biggest + "。")
            if biggest
            else "本轮过程分没有扣分。",
            "",
        ]
        used = set()
        for _, loss, ref, st, m in sorted(evidence, key=lambda r: (-r[0], -r[1])):
            if m["code"] in used:
                continue
            used.add(m["code"])
            e = data["eps"][ref]
            lines.append(
                f"- [{e['level']} · {e['key']} · 第 {e['attempt']} 次第 {st['i']} 步](index.html#{ref}/{st['i']}) 的单步得分为 {st['score']:.2f}，其中 {m['code']} 扣 {loss:.2f} 分。{m['why']}"
            )
            if len(used) == 3:
                break
        lines += [""]
    lines += [
        "## 如何复核",
        "",
        "原 GPT 记录保留历史成绩。为使模型间的成本可比较，主表将同一道题在所有已核验模型与控制层中的最低成功 Token、最低成功总用时分别作为资源效率基准，计入失败重试。原单模型口径、共同口径和去成本结果均见[成绩汇总](overview.csv)。",
        "",
        "过程分剔除任务结果并按有效权重归一。综合分含结果。单步只计当步适用的指标，资源成本按整题结算。1/k 依次为 100%、50%、33.33%，三次均未通过为 0%。逐题平均与七类等权分别列示。未发生的评分机会留空，不按满分处理。",
        "",
        "所有模型遵循同题同层相同的开局协议。每次尝试独立会话，后续依据各自的动作获得反馈。Kimi 与 DeepSeek 新测在发送前核查输入历史和回执。GPT 依据封存的应用层记录复核，未保留逐条完整厂商请求。公开依据、操作目的和视频用于复查，模型仅接收题面、工具定义和本局图文反馈。模型推理强度、分词、缓存、并发与服务延迟可能不同。",
        "",
        "DeepSeek 指定版本由[官方模型表](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)中的 deepseek-flash 别名映射，显式请求 [Max](https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/)。[Kimi K3.1 Pro](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart) 请求 High。此处说明的是接入配置，实测范围以表中已核验模型为准。",
        "",
        "[逐层逐类](domains.csv) · [逐题](cases.csv) · [逐次尝试](attempts.csv) · [指标扣分账单](ledger.csv) · [上下文指纹](isolation.csv) · [评分规则](rules.csv) · [完整数据](comparison.json)",
    ]
    extra = data["checks"]["infrastructure"]
    lines += [
        "",
        "## 计量范围与中断",
        "",
        "Kimi、DeepSeek 的[请求与步骤对应表](request-map.csv)按实际请求分配，收尾文本独立列出。GPT 原始记录只有整次用量。时间为各次尝试的累计墙钟秒，包含工具和网络。在并发执行时不能把累计秒理解成实际等待时间。",
        "",
        "另列 "
        + str(len(extra))
        + " 次因接入或本机异常而排除的运行，已知用量 "
        + format(sum(x["tokens"] for x in extra), ",")
        + " Token。这些运行不计为任务失败或重试，实际计费以平台账单为准。见[额外用量](infrastructure.csv)和[用量核对](usage.csv)。",
    ]
    if any(e["model"] == "deepseek" for e in extra):
        lines += [
            "",
            "DeepSeek 的首次接入中，服务返回项与框架重新序列化后的形式未通过匹配。已将该回合与主测分开。后续发出的辅助项直接取自同一会话刚收到的模型响应，逐个绑定工具调用编号。没有读取别的模型的响应。",
        ]
    for item in data["checks"]["recovered"]:
        ref = item["ref"]
        e = data["eps"][ref]
        lines += [
            "",
            f"[{labels[e['family']]} · {e['level']}/{e['key']}](index.html#{ref}/1) 已封存答案并收齐厂商用量，随后清理本机临时目录出错。按时间顺序采用最早的完整提交（{item['tokens']:,} Token，{item['seconds']:.3f} 秒）。通过原框架离线重放动作后完成判分。原始输入输出、时长、用量及中断原件均保留，未使用重复提交替换答案。",
        ]
    lines += [
        "",
        "## 原量表的边界情况",
        "",
        "有物理读数不一定满足题目要求。动作被正常执行时 A1 仍得分，但力度不在范围内、节距无法解码或没有新增证据时 X1 为 0，不据此排除其他候选。C1 遇到无有效节距时按原规则计 0。接口拒绝、预算越界由 A1 记录。按原裁判确定每次成败。扩展处理前后 GPT 的 122 次尝试逐步核对一致。",
    ]
    near = [
        (1.55 - s["reply"]["hold_N"], ref, s)
        for ref, e in data["eps"].items()
        if e["domain"] in {"D1", "D2", "D5", "D6"}
        for s in e["steps"]
        if s["reply"].get("mode") == "press"
        and s["reply"].get("status") == "measured"
        and 1.54 <= s["reply"].get("hold_N", 0) < 1.55
    ]
    if near:
        diff, ref, st = min(near, key=lambda item: item[0])
        e = data["eps"][ref]
        lines += [
            "",
            f"最接近底垫下限的一次无效按压来自 [{labels[e['family']]} · {e['level']}/{e['key']} 第 {e['attempt']} 次第 {st['i']} 步](index.html#{ref}/{st['i']})。实测 {st['reply']['hold_N']:.3f} N，低于 1.550 N 下限 {diff:.3f} N。按返回的三位小数应用原阈值，不先四舍五入到两位。后续评测可同时报告距阈值的连续偏差，区分接近达标和大幅偏离。",
        ]
    for family, display in labels.items():
        cases = [e for e in data["eps"].values() if e["family"] == family]
        n = sum(bool(st.get("postStop")) for e in cases for st in e["steps"])
        if n:
            lines += [
                "",
                f"{display} 有 {n} 次在已停机后继续发出的运动请求。器械未重启，也没有产生新的峰值。真实停机按发生停机的尝试计数，触发停机的动作按 C2 记录，后续被拒请求按 A1 计零。",
            ]
    (OUTPUT / "report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    render(run.read(OUTPUT / "comparison.json"))
