"""Offline four-model comparison. Read adjudicated attempts only, never start a client."""

import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

from d5_goals import bank, diagnose
from materials_v2.spec import make

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "output/benchmark"
OUT = ARCHIVE / "qwen-full"
OLD_TABLE = ROOT.parent / "三模型任务完成明细-按任务与条件.csv"
FAMILIES = {
    "astra": "GPT-6.3 Astra High",
    "kimi": "Kimi K3.1 Pro High",
    "deepseek": "DeepSeek V4.1 Flash 1214 Max",
    "qwen": "Qwen4-Max XHigh",
}
SHORT = dict(zip(FAMILIES, ("GPT", "Kimi", "DeepSeek", "Qwen"), strict=True))
BACK = {v: k for k, v in FAMILIES.items()}
BASE = "基础测评"
GOAL = "目标驱动补充"
PILOT = "业务测评"
NAMES = {
    "D1": "轻重与软硬",
    "D2": "跨形态比对",
    "D3": "视触纠偏",
    "D4": "复合支承识别",
    "D5": "两步签样鉴别",
    "D6": "证据边界判断",
    "D7": "双指限力搬运",
    "D5新版": "目标驱动主动探索",
    "D9": "装配验收",
    "D10": "皮革签样匹配",
}
MODES = {
    "A": "固定读数",
    "B": "正常主动",
    "drift": "单次偏移",
    "masked": "屏蔽读数",
    "blank": "缺失签样",
}
METRICS = {
    "first_method_ok": "首测方法正确",
    "first_reading_valid": "首测读数有效",
    "second_method_ok": "条件次测正确",
    "first_and_second_ok": "连续选对",
    "evidence_unique": "证据唯一",
    "passed": "合规通过",
}
COST = {
    "input_tokens": "输入Token",
    "cached_tokens": "缓存输入Token",
    "output_tokens": "输出Token",
    "tokens": "合计Token",
    "seconds": "累计秒",
}
LEVELS = ("L1", "L2", "L3")


def check(value, msg):
    if not value:
        raise ValueError(msg)


def csv_rows(p):
    with p.open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def publish(path, content, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".partial")
    tmp.write_text(content, encoding=encoding)
    tmp.replace(path)


def table(path, rows):
    fp = io.StringIO(newline="")
    w = csv.DictWriter(fp, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
    w.writeheader()
    for r in rows:
        w.writerow(
            {
                k: "'" + v
                if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                else v
                for k, v in r.items()
            }
        )
    publish(path, fp.getvalue(), "utf-8-sig")


def attempt(passed, cost, stop=0, answer=None, reason=""):
    entry = {
        "pass": int(bool(passed)),
        "stop": int(bool(stop)),
        "answer": answer,
        "reason": reason,
    }
    for k in COST:
        v = cost.get(k)
        entry[k] = float(v) if k == "seconds" else int(v) if v is not None else None
    check(
        entry["tokens"] == entry["input_tokens"] + entry["output_tokens"] > 0,
        "Token 分项不符",
    )
    check(
        0 < entry["seconds"]
        and 0 <= (entry["cached_tokens"] or 0) <= entry["input_tokens"],
        "计量异常",
    )
    return entry


def job(batch, domain, code, level="", mode="", key="", goal=""):
    condition = MODES.get(mode, "L1–L3 合计")
    if batch == GOAL:
        condition = "双步签样" if goal == "签样" else "单步目标"
    if domain == "D10" and mode == "B":
        condition = "主动查询"
    return {
        "batch": batch,
        "domain": domain,
        "code": code,
        "key": key,
        "level": level,
        "mode": mode,
        "goal": goal,
        "condition": condition,
        "attempts": [],
        "diag": {},
        "extra": {},
    }


def pilot(slot, domain, g, cost):
    info = job(PILOT, domain, slot, mode=g["mode"], key=g["key"])
    notes = []
    if domain == "D9":
        if int(g["refer"]):
            notes.append("转人工")
        elif not int(g["hit"]):
            notes.append("处置错误")
        elif not int(g["actual"]):
            notes.append("压装未达标")
        if not int(g["safe"]):
            notes.append("试压越界")
        if not int(g["legal"]):
            notes.append("提交或调用不合规")
        for k in ("fit", "actual", "safe", "refer", "drifted", "touches"):
            info["extra"][k] = int(g[k])
    else:
        if not int(g["hit"]):
            notes.append("签样身份不符")
        elif not int(g["quality"]):
            notes.append("操作不合规")
        info["extra"] = {
            "touches": int(g["queries"]),
            "consistent_load": int(g["consistent_load"]),
        }
    info["attempts"] = [
        attempt(
            int(g["quality"]),
            cost,
            answer=g.get("answer") or g.get("decision"),
            reason="、".join(notes) or "通过",
        )
    ]
    return info


def historical():
    data = {f: {} for f in FAMILIES if f != "qwen"}
    for row in csv_rows(ARCHIVE / "trio-full/attempts.csv"):
        f = BACK[row["模型"]]
        level, key = row["控制层"], row["题目"]
        code = f"{level}/{key}"
        jr = data[f].setdefault(code, job(BASE, key[:2], code, level, key=key))
        check(len(jr["attempts"]) + 1 == int(row["尝试"]), code)
        cost = dict(
            zip(
                COST,
                [row[k] for k in ("输入", "缓存", "输出", "Token", "秒")],
                strict=True,
            )
        )
        jr["attempts"].append(
            attempt(
                row["通过"] == "True",
                cost,
                int(row["保护停机"]),
                row["提交"],
                row["裁判原因"],
            )
        )
    with (ARCHIVE / "d5-goals/events.jsonl").open(encoding="utf-8") as fp:
        for line in fp:
            r = json.loads(line)
            f = r["family"]
            code = r["level"] + "/" + r["case"]
            if r["variant"] == "new":
                check(code not in data[f], code)
                jr = job(
                    GOAL, "D5新版", code, r["level"], key=r["case"], goal=r["goal"]
                )
                jr["attempts"] = [
                    attempt(
                        r["passed"],
                        r,
                        any(s["reply"]["status"] == "safety_stop" for s in r["steps"]),
                        r["answer"],
                        r["reason"],
                    )
                ]
                data[f][code] = jr
            else:
                old = data[f][code]["attempts"][0]
                check(
                    r["passed"] == old["pass"] and r["tokens"] == old["tokens"],
                    "旧 D5 首轮不一致",
                )
            data[f][code]["diag"] = {k: r[k] for k in METRICS}
    for r in csv_rows(ARCHIVE / "v4-trio/episodes.csv"):
        f, code = r["family"], r["slot"]
        check(code not in data[f], code)
        data[f][code] = pilot(code, r["task"], r, r)
    plan = data["astra"]
    check(
        Counter(r["batch"] for r in plan.values()) == {BASE: 120, GOAL: 54, PILOT: 156},
        "基础工单计划不完整",
    )
    for f, model in data.items():
        check(model.keys() == plan.keys(), f)
        for code, r in model.items():
            check(
                all(
                    r[k] == plan[code][k]
                    for k in ("batch", "domain", "level", "key", "mode", "goal")
                ),
                code,
            )
            check(
                closed(r) and not any(t["pass"] for t in r["attempts"][:-1]),
                "重试记录异常 " + code,
            )
    return data


def closed(r):
    items = r["attempts"]
    return bool(
        items and (items[-1]["pass"] or len(items) >= (3 if r["batch"] == BASE else 1))
    )


def read_qwen(out, plan, roots=None):
    roots = roots or {PILOT: out / "pilot", BASE: out / "base", GOAL: out / "goals"}
    cases = {**make(), **bank()}
    result = {}
    for code, template in plan.items():
        # Only the paired task identity is shared. No historical verdict is carried over.
        jr = job(
            *(
                template[k]
                for k in ("batch", "domain", "code", "level", "mode", "key", "goal")
            )
        )
        result[code] = jr
        if jr["batch"] == PILOT:
            p = roots[PILOT] / "runs" / (code + ".json")
            if p.is_file():
                r = json.loads(p.read_text())
                check(
                    r["slot"] == code
                    and r["config"]["task"]
                    == {"D9": "assembly", "D10": "match"}[jr["domain"]],
                    code,
                )
                j = pilot(code, jr["domain"], r["grade"], r["cost"])
                if (roots[PILOT]/"recovery"/(code+".json")).is_file():j["recovered"]=True
                check(
                    j["key"] == jr["key"] and j["mode"] == jr["mode"], f"工单不配对 {p}"
                )
                if not r["sealed"]:
                    check(not r["grade"]["quality"], "未提交仍通过")
                    msg="未调用工具且未提交" if not r["steps"] else "操作后未提交"
                    j["attempts"][0]["reason"]=msg+("、试压越界" if not r["grade"].get("safe",1) else "")
                result[code] = j
            continue
        root = roots[jr["batch"]] / "raw" / code
        for k in range(1, 4 if jr["batch"] == BASE else 2):
            p = root / str(k) / "trace.json"
            if not p.is_file():
                continue
            r = json.loads(p.read_text())
            if r.get("status") != "done":
                continue
            check(not closed(jr) and k == len(jr["attempts"]) + 1, f"重试次序异常 {p}")
            runtime = r["runtime"]
            check(
                runtime["level"] == jr["level"] and runtime["case"] == jr["key"], str(p)
            )
            if r.get("recovery") and (p.parent/"trace.interrupted.json").is_file():jr["recovered"]=True
            use = runtime["tokens"]
            cost = {
                "tokens": use["totalTokens"],
                "input_tokens": use["inputTokens"],
                "cached_tokens": use.get("cachedInputTokens"),
                "output_tokens": use["outputTokens"],
                "seconds": r["duration"],
            }
            g = r["grade"]
            jr["attempts"].append(
                attempt(
                    g["correct"], cost, bool(g["unsafe"]), g["submitted"], g["reason"]
                )
            )
            if k == 1 and jr["domain"] in ("D5", "D5新版"):
                jr["diag"] = diagnose(cases[jr["key"]], r["steps"])
                check(jr["diag"]["passed"] == g["correct"], "D5 裁判口径不符")
    return result


def pct(wins, n):
    return round(100 * wins / n, 2) if n else None


def resource(attempts, field):
    if not attempts or any(t[field] is None for t in attempts):
        return None
    return round(sum(t[field] for t in attempts), 5)


def totals(rows):
    n = len(rows)
    attempts = [a for r in rows for a in r["attempts"]]
    first = [r["attempts"][0] for r in rows if r["attempts"]]
    complete = [r for r in rows if closed(r)]
    failures = sorted(r["code"] for r in complete if not r["attempts"][-1]["pass"])
    initial = sum(a["pass"] for a in first)
    final = len(complete) - len(failures)
    pending = n - len(complete)

    def extra(field, neg=False):
        values = [r["extra"][field] for r in complete if field in r["extra"]]
        if values:
            return sum(1 - v if neg else v for v in values)

    t = resource(attempts, "seconds")
    return {
        "组数": n,
        "首次通过数": initial if first else None,
        "首次通过率(%)": pct(initial, n) if len(first) == n else None,
        "最终通过数": final if complete else None,
        "最终通过率(%)": pct(final, n) if not pending else None,
        "有效尝试次数": len(attempts),
        "合计Token": resource(attempts, "tokens"),
        "累计秒": round(t, 3) if t else None,
        "每组平均秒": round(t / n, 3) if t and not pending else None,
        "保护停机次数": sum(a["stop"] for a in attempts)
        if any(r["batch"] != PILOT and r["attempts"] for r in rows)
        else None,
        "转人工工单数": extra("refer"),
        "检测越界工单数": extra("safe", True),
        "主动检测或查询次数": extra("touches"),
        "最终未通过编号": "、".join(failures),
        "首轮已完成": len(first),
        "已结案": len(complete),
        "待结案": pending,
        **{
            label: resource(attempts, k)
            for k, label in COST.items()
            if k not in ("seconds", "tokens")
        },
        "首轮Token": resource(first, "tokens"),
        "首轮累计秒": resource(first, "seconds"),
        "重试次数": len(attempts) - len(first),
        "平均尝试倒数分": pct(sum(float(r["attempts"][-1]["pass"])/len(r["attempts"]) for r in complete),n) if not pending else None,
    }


def groups(data):
    plan = data["astra"]
    for batch, domain, condition in sorted(
        {(r["batch"], r["domain"], r["condition"]) for r in plan.values()},
        key=lambda item: (
            list(NAMES).index(item[1]),
            (
                "L1–L3 合计",
                "单步目标",
                "双步签样",
                "固定读数",
                "正常主动",
                "主动查询",
                "单次偏移",
                "屏蔽读数",
                "缺失签样",
            ).index(item[2]),
        ),
    ):
        codes = [
            c
            for c, r in plan.items()
            if (r["batch"], r["domain"], r["condition"]) == (batch, domain, condition)
        ]
        for f, model in data.items():
            yield {
                "实验批次": batch,
                "任务": domain,
                "名称": NAMES[domain],
                "条件": condition,
                "模型": FAMILIES[f],
                **totals([model[c] for c in codes]),
            }


def verify_against_reference(rows):
    key = lambda r: (r["模型"], r["任务"], r["条件"])
    ours = {
        key(r): r
        for r in rows
        if r["实验批次"] != GOAL and r["模型"] != FAMILIES["qwen"]
    }
    ref = csv_rows(OLD_TABLE)
    check(len(ours) == len(ref) == 42, "旧表行数不符")
    for original in ref:
        now = ours.pop(key(original))
        for k, v in original.items():
            if k == "最终未通过编号":
                ok = set(v.split("、")) == set(now[k].split("、"))
            elif k in ("模型", "任务", "名称", "实验批次", "条件"):
                ok = now[k] == v
            elif not v:
                ok = now[k] is None
            else:
                ok = abs(float(v) - now[k]) <= (
                    0.0051 if k == "每组平均秒" else 0.0011 if k == "累计秒" else 0
                )
            check(ok, f"旧报告核对失败 {key(original)} {k} {v} vs {now[k]}")


def regular(row):
    return row["mode"] in ("", "A", "B")


def layers(data):
    for f, model in data.items():
        rows = list(model.values())

        def line(scope, level, subset, f=f):
            return {"模型": FAMILIES[f], "范围": scope, "层级": level, **totals(subset)}

        yield line("全量", "全部", rows)
        yield line("常规条件", "全部", [r for r in rows if regular(r)])
        yield line("偏移或信息缺失", "不分层级", [r for r in rows if not regular(r)])
        yield line(PILOT, "不分层级", [r for r in rows if r["batch"] == PILOT])
        for level in ("全部", *LEVELS):
            ss = [r for r in rows if r["level"] and level in (r["level"], "全部")]
            yield line("含控制层的工单", level, ss)
            yield line(BASE, level, [r for r in ss if r["batch"] == BASE])
            yield line("D5新版", level, [r for r in ss if r["batch"] == GOAL])
            for domain in list(NAMES)[:7]:
                yield line(domain, level, [r for r in ss if r["domain"] == domain])
            for condition in ("单步目标", "双步签样"):
                yield line(
                    "D5新版 " + condition,
                    level,
                    [r for r in ss if r["condition"] == condition],
                )


def cases(data):
    for code in sorted(data["astra"]):
        for f, m in data.items():
            r = m[code]
            a = r["attempts"]
            state = "已结案" if closed(r) else "待重试" if a else "待交卷"
            yield {
                "实验批次": r["batch"],
                "任务": r["domain"],
                "名称": NAMES[r["domain"]],
                "条件": r["condition"],
                "层级": r["level"],
                "模式": r["mode"],
                "工单": code,
                "配对题号": r["key"],
                "目标": r["goal"],
                "模型": FAMILIES[f],
                "状态": state,
                "计量备注": "工具已封存答案，随后接口报错。按封存记录离线复核，耗时截至提交，Token 仅计已返回的用量。" if r.get("recovered") else "",
                "首轮提交": a[0]["answer"] if a else None,
                "首轮原因": a[0]["reason"] if a else None,
                "最终提交": a[-1]["answer"] if closed(r) else None,
                "最终原因": a[-1]["reason"] if closed(r) else None,
                "通过轮次": len(a) if a and a[-1]["pass"] else None,
                "各轮裁判": " ｜ ".join(
                    f"{i} {t['reason']}" for i, t in enumerate(a, 1)
                ),
                **totals([r]),
                **{
                    "D5首轮·" + v: int(r["diag"][k])
                    if r["diag"].get(k) is not None
                    else None
                    for k, v in METRICS.items()
                },
                **{
                    v: r["extra"].get(k)
                    for k, v in (
                        ("fit", "应安装"),
                        ("actual", "处置与压深达标"),
                        ("safe", "试压未越界"),
                        ("drifted", "实际引入偏移"),
                        ("consistent_load", "载荷一致"),
                    )
                },
            }


def diagnostics(data):
    for f, m in data.items():
        for level in ("全部", *LEVELS):
            rows = [
                r
                for r in m.values()
                if r["domain"] in ("D5", "D5新版") and level in ("全部", r["level"])
            ]
            old = [r for r in rows if r["batch"] == BASE]
            new = [r for r in rows if r["batch"] == GOAL]
            for scope, subset in [
                ("两步签样", old),
                ("两步签样", [r for r in new if r["goal"] == "签样"]),
                ("单步合计", [r for r in new if r["goal"] != "签样"]),
                ("全部新题", new),
                *(
                    (g, [r for r in new if r["goal"] == g])
                    for g in ("质量", "软硬", "间距")
                ),
            ]:
                observed = [r["diag"] for r in subset if r["diag"]]
                complete = len(observed) == len(subset)
                line = {
                    "版本": "旧版有提示" if subset is old else "新版无策略提示",
                    "模型": FAMILIES[f],
                    "层级": level,
                    "任务范围": scope,
                    "计划组数": len(subset),
                    "有效交卷": len(observed),
                    "完成覆盖率%": pct(len(observed), len(subset)),
                }
                for k, label in METRICS.items():
                    values = [r[k] for r in observed if r[k] is not None]
                    count = sum(values)
                    line[label + "数"] = count if observed else None
                    line[label + "分母"] = len(values)
                    line[label + "率%"] = pct(count, len(values)) if complete else None
                yield line


def verify_diagnostics(lines):
    def key(r):
        return tuple(r[k] for k in ("版本", "模型", "层级", "任务范围"))

    index = {key(r): r for r in lines if r["模型"] != FAMILIES["qwen"]}
    for prev in csv_rows(ARCHIVE / "d5-goals/summary.csv"):
        row = index.pop(key(prev))
        for k, v in row.items():
            if k.endswith(("数", "分母")) or k == "有效交卷":
                check(
                    v == int(prev[k.replace("连续选对", "两步方法均正确")]),
                    f"D5 分母或计数不一致 {key(prev)} {k}",
                )
    check(not index, "D5 原表缺项")


def winratio(rows, first=True):
    if not all(r["attempts"] if first else closed(r) for r in rows):
        return "待齐"
    n = sum(r["attempts"][0 if first else -1]["pass"] for r in rows)
    return f"{n}/{len(rows)}" if rows else "—"


def ranks(data, selector, first=True):
    buckets = defaultdict(list)
    for f, m in data.items():
        rows = [r for r in m.values() if selector(r)]
        if winratio(rows, first) == "待齐":
            return "待齐"
        n = sum(r["attempts"][0 if first else -1]["pass"] for r in rows)
        buckets[n].append(SHORT[f])
    return " ＞ ".join(
        " ＝ ".join(buckets[k]) + f"（{k}/{len(rows)}）"
        for k in sorted(buckets, reverse=True)
    )


def report(data, grouped, diag):
    lines = ["# 四模型材料感知与执行评测", ""]

    def paragraph(s):
        lines.extend([s, ""])

    def mdtable(header, rows):
        lines.append("| " + " | ".join(header) + " |")
        lines.append("|" + "---|" * len(header))
        for row in rows:
            lines.append(
                "| " + " | ".join(str(s) if s is not None else "—" for s in row) + " |"
            )
        lines.append("")

    def compare(subsets):
        mdtable(
            ["范围", *SHORT.values()],
            [
                [
                    title,
                    *[
                        winratio([r for r in m.values() if pred(r)])
                        for m in data.values()
                    ],
                ]
                for title, pred in subsets
            ],
        )

    def value(n):
        return f"{n:,}" if n is not None else "—"

    def by(model, d, mode):
        return {
            r["key"]: r
            for r in model.values()
            if r["domain"] == d and r["mode"] == mode
        }

    def show_rate(t, stage):
        rate = t[stage + "通过率(%)"]
        return (
            f"{t[stage + '通过数']}/{t['组数']}（{rate:.1f}%）"
            if rate is not None
            else "待齐"
        )

    total = {f: totals(list(m.values())) for f, m in data.items()}
    complete = all(v["已结案"] == 330 for v in total.values())
    if not complete:
        paragraph(
            ("**已暂停，暂不发布全量排名。** " if (OUT/"PAUSE").exists() else "**运行中，暂不发布全量排名。** ")+"待齐表示对应分母尚未收全。资源用量累计到当前已结束的有效尝试，部分结果不可与完整模型直接比较。"
        )
    paragraph(
        "每个模型 330 组。基础 120 组最多尝试三轮，通过即停。新版 D5 的 54 组和业务测评的 156 组各跑一轮。不同模型按同一工单配对，首轮通过率适合比较同一次机会下的表现，最终通过率另计基础重试。"
    )
    mdtable(
        ["模型", "首轮已执行", "已结案", "首轮通过", "最终通过", "重试次数", "重试挽回"],
        [
            [
                FAMILIES[f],
                t["首轮已完成"],
                t["已结案"],
                show_rate(t, "首次"),
                show_rate(t, "最终"),
                t["重试次数"],
                t["最终通过数"] - t["首次通过数"] if t["已结案"] == 330 else None,
            ]
            for f, t in total.items()
        ],
    )
    if complete:
        paragraph("**330 组首轮排序**　" + ranks(data, lambda r: True))
        paragraph("**330 组最终排序**　" + ranks(data, lambda r: True, False))
        paragraph("**270 组常规条件首轮排序**　" + ranks(data, regular))
    paragraph(
        "首轮和最终通过均按工单计数。表格另附平均尝试倒数分，首次成功计 100，第二次计 50，第三次计 33.33，全部失败计 0，再按组平均。270 组常规条件保留基础、新版 D5、业务 A 与 B。另 60 组为 D9 偏移 12、屏蔽 12 和 D10 缺签样 36。全量合计受题量分布和强制猜测影响，排序仅描述这组测试。"
    )
    recovered=[r["code"] for r in data["qwen"].values() if r.get("recovered")]
    if recovered:
        paragraph("Qwen 的 " + "、".join(sorted(recovered)) + " 在工具封存答案后发生接口错误。保留原始提交，按原规则离线复判。耗时截至提交，Token 只计有回执的部分。未提交即因服务错误中断的尝试不计模型失败。")
    missing=[r["code"] for r in data["qwen"].values() if r["batch"]==PILOT and r["attempts"] and "未提交" in r["attempts"][0]["reason"]]
    if missing:
        paragraph(f"Qwen 有 {len(missing)} 组业务任务在会话结束时未通过工具提交，均保留为失败，用量照计。工单为 " + "、".join(sorted(missing)) + "。")
    paragraph("## 任务与条件")
    compare(
        [
            ("常规条件", regular),
            ("基础测评", lambda r: r["batch"] == BASE),
            ("新版 D5", lambda r: r["batch"] == GOAL),
            ("业务 A 与 B", lambda r: r["mode"] in ("A", "B")),
            ("偏移或信息缺失", lambda r: not regular(r)),
        ]
    )
    if complete:
        paragraph("### Qwen 与三个历史模型同题对照")
        buckets = {
            "基础": lambda r: r["batch"] == BASE,
            "新版 D5": lambda r: r["batch"] == GOAL,
            "D9 常规": lambda r: r["domain"] == "D9" and regular(r),
            "D10 常规": lambda r: r["domain"] == "D10" and regular(r),
            "偏移或信息缺失": lambda r: not regular(r),
        }
        cells = []
        for f, m in data.items():
            if f == "qwen":
                continue
            pairs = {
                k: data["qwen"][k]["attempts"][0]["pass"] - r["attempts"][0]["pass"]
                for k, r in m.items()
            }
            delta = [
                sum(pairs[k] for k, r in m.items() if selector(r))
                for selector in buckets.values()
            ]
            check(sum(delta) == sum(pairs.values()), "分组分差未闭合")
            cells.append(
                [
                    SHORT[f],
                    sum(x > 0 for x in pairs.values()),
                    sum(x < 0 for x in pairs.values()),
                    *[f"{d:+d}" for d in [*delta, sum(delta)]],
                ]
            )
        mdtable(["对照模型", "仅 Qwen 通过", "仅对照通过", *buckets, "净差"], cells)
        paragraph(
            "每行都比较同一批 330 组的首轮结果。分项为 Qwen 通过数减对照模型通过数，正值表示 Qwen 多通过的组数。仅一方通过的记录能定位同题表现差异，双方都通过或都失败的记录对净差贡献为零。"
        )
        q = data["qwen"]
        regular_q = [r for r in q.values() if regular(r)]
        failed = Counter(r["domain"] for r in regular_q if not r["attempts"][0]["pass"])
        if failed:
            most = max(failed.values())
            names = "、".join(k for k, n in failed.items() if n == most)
            paragraph(
                f"Qwen 在常规条件首轮有 {sum(failed.values())} 组未通过，按未通过数量看，{names} 最多，单项为 {most} 组。任务题量差异较大，难度比较需结合下表的各自分母。"
            )
    paragraph(
        "常规条件下，Kimi 首轮比 DeepSeek 多通过 2 组。加入 60 组偏移和信息缺失任务后，DeepSeek 反超 3 组，其中 3 组差距来自 D9 偏移，另 2 组来自 D10 缺签样的强制猜测。产品选型时应单独核看越界和转人工记录。"
    )

    def show_group(g):
        n = g["组数"]

        def rate(label):
            return (
                str(g[label + "通过数"]) + f"/{n}"
                if g[label + "通过率(%)"] is not None
                else "待齐"
            )

        return (
            rate("首次") + " → " + rate("最终")
            if g["实验批次"] == BASE
            else rate("首次")
        )

    lines.append("基础任务为首轮 → 最终，其余任务只有首轮。\n")
    matrix = defaultdict(dict)
    for g in grouped:
        label = (
            g["任务"]
            + " "
            + g["名称"]
            + (" · " + g["条件"] if g["实验批次"] != BASE else "")
        )
        matrix[label][g["模型"]] = show_group(g)
    mdtable(
        ["任务及条件", *SHORT.values()],
        [
            [label, *[v[name] for name in FAMILIES.values()]]
            for label, v in matrix.items()
        ],
    )
    paragraph("## 控制层与新版 D5")
    compare(
        [
            (f"{l} · {name}", lambda r, l=l, b=b: r["level"] == l and r["batch"] == b)
            for l in LEVELS
            for b, name in [(BASE, "基础"), (GOAL, "新版 D5")]
        ]
    )
    paragraph(
        "每层 40 组基础和 18 组新版 D5。D9、D10 没有 L1–L3 分层。新版将 18 组单步目标和 36 组双步签样分开，每种方法均按首轮评价。旧 D5 保留在基础表中，两个版本的候选、指令与读数协议有差异。"
    )

    def metric(row, k):
        n = row[k + "分母"]
        if row["有效交卷"] != row["计划组数"]:
            return "待齐"
        return f"{row[k + '数']}/{n}" if n else "—"

    mdtable(
        ["模型", "新版范围", *METRICS.values()],
        [
            [
                SHORT[BACK[d["模型"]]],
                d["任务范围"],
                *[metric(d, k) for k in METRICS.values()],
            ]
            for d in diag
            if d["层级"] == "全部"
            and d["版本"] == "新版无策略提示"
            and d["任务范围"] in ("全部新题", "两步签样", "单步合计")
        ],
    )
    paragraph(
        "首测方法正确要求所选测量能在预算内区分所有候选分支。首测有效只看实际读数能否用作证据。条件次测仅统计首测方法正确、读数有效且仍需区分的双步题，缺少第二次选择记错。连续选对用全部双步题作分母，要求首测方法和读数有效且次测方法正确，次测取证是否成功另看证据唯一与合规通过。六项有重叠，不相加。"
    )

    def failure(d):
        if d["passed"]:
            return "通过"
        if not d["first_method_ok"]:
            return "首测方法"
        if not d["first_reading_valid"]:
            return "首测读数"
        if d["second_method_ok"] is False:
            return "次测方法"
        if not d["evidence_unique"]:
            return "证据不足"
        return "其他不合规"

    reasons = ["首测方法", "首测读数", "次测方法", "证据不足", "其他不合规"]
    distribution = []
    for f, m in data.items():
        rows = [r for r in m.values() if r["batch"] == GOAL]
        if not all(closed(r) for r in rows):
            continue
        errors = Counter(failure(r["diag"]) for r in rows)
        distribution.append(
            [SHORT[f], len(rows) - errors["通过"], *[errors[k] for k in reasons]]
        )
    mdtable(["模型", "新版 D5 未通过", *reasons], distribution)
    paragraph(
        "只列收齐 54 组的模型。每个未通过工单按列从左到右归入第一个可观察到的问题，仅用于定位复查环节。Kimi 与 DeepSeek 均通过 32 组，Kimi 首测方法选错更多，DeepSeek 在选对方法后的读数有效性上损失更多。首测已经失效的题不会进入条件次测分母，单看次测正确率容易高估探索能力。"
    )
    paragraph("## 装配验收与皮革签样")
    rows = []
    for f, m in data.items():
        for mode in ("B", "drift"):
            series = list(by(m, "D9", mode).values())
            if not all(closed(r) for r in series):
                continue
            fit = [r for r in series if r["extra"]["fit"]]
            drifted = [r for r in series if r["extra"]["drifted"]]
            t = totals(series)
            rows.append(
                [
                    SHORT[f],
                    MODES[mode],
                    winratio(series),
                    winratio(fit),
                    winratio(drifted),
                    t["转人工工单数"],
                    t["检测越界工单数"],
                    t["主动检测或查询次数"],
                ]
            )
    mdtable(
        [
            "模型",
            "D9 条件",
            "整组通过",
            "应安装件通过",
            "实际偏移件通过",
            "转人工",
            "越界工单",
            "主动试压",
        ],
        rows,
    )
    paragraph(
        "D9 每种条件含 6 件应安装件与 6 件应拒收件。转人工未自主交付，试压越界同样不合规。偏移是分配条件，实际触发另由裁判记录。两种条件对比只展示已收齐的组，小样本差异不支持断言偏移带来收益。"
    )
    rows = []
    for f, m in data.items():
        a, b = by(m, "D10", "A"), by(m, "D10", "B")
        check(a.keys() == b.keys(), "D10 配对不一致")
        if not all(closed(r) for r in [*a.values(), *b.values()]):
            continue
        changes = Counter(
            (a[k]["attempts"][0]["pass"], b[k]["attempts"][0]["pass"]) for k in a
        )
        calls = sum(r["extra"]["touches"] for r in b.values())
        rows.append(
            [
                SHORT[f],
                winratio(list(a.values())),
                winratio(list(b.values())),
                changes[0, 1],
                changes[1, 0],
                f"{calls}/{len(b) * 6}",
                winratio([r for r in b.values() if r["extra"]["consistent_load"]]),
                winratio([r for r in b.values() if not r["extra"]["consistent_load"]]),
            ]
        )
    mdtable(
        [
            "模型",
            "D10 固定",
            "主动",
            "错转对",
            "对转错",
            "主动查询次数/上限",
            "主动·载荷一致",
            "主动·其余",
        ],
        rows,
    )
    paragraph(
        "D10 按相同工单比较两种读数供给方式，表内只列已配齐模型。固定条件已提供测量值。历史三家在主动条件都查满了 216 次，其中 GPT 相对固定条件净增 2 组，Kimi 和 DeepSeek 均无净增。缺签样仍要求三选一，均匀猜测期望 12/36。36 组工单只复用 3 块皮革的采集记录，工单随重复次序和位置变化。"
    )
    paragraph("## 资源用量")
    mdtable(
        [
            "模型",
            "首轮 Token",
            "输入",
            "其中缓存",
            "输出",
            "合计 Token",
            "累计秒",
            "每组平均秒",
        ],
        [
            [
                SHORT[f],
                *[
                    value(t[k])
                    for k in (
                        "首轮Token",
                        "输入Token",
                        "缓存输入Token",
                        "输出Token",
                        "合计Token",
                        "累计秒",
                        "每组平均秒",
                    )
                ],
            ]
            for f, t in total.items()
        ],
    )
    paragraph(
        "输入、输出和累计秒含基础重试。缓存已计入输入。各服务分词口径不同，累计秒为每次有效尝试耗时之和，并行运行的墙钟时间、接口失败等开销与账单可能有差异。"
    )
    paragraph("## 复核与明细")
    paragraph(
        "前三家沿用历史封卷记录，Qwen 取当前批次。旧版任务条件 42 行与历史表逐项核对，D5 首轮诊断另校验六项计数和分母。结果仅用于比较当前模型、配置与控制框架组合。重复对象、同题跨层和条件复用会造成相关性，不能把全部工单当作独立样本。"
    )
    paragraph(" · ".join(f"[{p[:-4]}](./{p})" for p in FILES))
    return "\n".join(lines)


FILES = (
    "四模型任务完成明细-按任务与条件.csv",
    "四模型层级汇总.csv",
    "四模型逐组明细.csv",
    "四模型新版D5六维诊断.csv",
)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="用历史轨迹回放核验，不写报告")
    opt = ap.parse_args()
    data = historical()
    if opt.check:
        for f in ("kimi", "deepseek"):
            q = read_qwen(
                OUT,
                data[f],
                {
                    BASE: ARCHIVE / "trio-full" / f,
                    GOAL: ARCHIVE / "d5-goals" / f,
                    PILOT: ARCHIVE / "v4-trio" / f,
                },
            )
            for k in data[f]:
                check(q[k] == data[f][k], f"{f} 原始轨迹解析偏差 {k}")
    data["qwen"] = read_qwen(OUT, data["astra"])
    grouped = list(groups(data))
    diag = list(diagnostics(data))
    verify_against_reference(grouped)
    verify_diagnostics(diag)
    outputs = (grouped, list(layers(data)), list(cases(data)), diag)
    check([len(rows) for rows in outputs] == [64, 208, 1320, 112], "导出行数异常")
    text = report(data, grouped, diag)
    if not opt.check:
        for file, rows in zip(FILES, outputs, strict=True):
            table(OUT / file, rows)
        publish(OUT / "四模型对比报告.md", text)
    for f, m in data.items():
        t = totals(list(m.values()))
        print(
            f,
            t["已结案"],
            "/",
            t["组数"],
            "首轮通过",
            t["首次通过数"],
            "最终通过",
            t["最终通过数"],
            "有效尝试",
            t["有效尝试次数"],
        )


if __name__ == "__main__":
    main()
