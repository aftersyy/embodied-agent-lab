"""Offline, retrospective scoring of MaterialSense V2. No API or agent access."""

import csv
import json
import math
import re
from collections import defaultdict
from functools import lru_cache
from itertools import permutations
from pathlib import Path
from statistics import mean

from materials_v2.judge import assess, fact
from materials_v2.motion import PRESETS
from materials_v2.run import d
from materials_v2.spec import LEVELS, NAMES
from materials_v2.transfer import assess as assess_t5
from process_review.replay import BASE, get, read
from process_review.replay import DEST as OLD

from .rules import AXES, NOTES, RULES

HERE = Path(__file__).resolve().parent
DEST = BASE.parent / "v2-process-scores"
DOMAINS = {**NAMES, "T5": "三步分支压力测"}
COLUMNS = ["A称", "A扫", "A按", "B称", "B扫", "B按"]
NICE = {"weigh": "称重", "scan": "扫纹", "press": "按压"}
MAIN = "main"
EXTRA = "extra"


def choice(book, ids, remaining):
    """Before observation, all possible branches must admit a policy."""

    def split(group, i):
        g = defaultdict(list)
        for n in group:
            g[book[n][i]].append(n)
        return [tuple(x) for x in g.values()]

    def terminal(g):
        return len({tuple(book[n]) for n in g}) == 1

    @lru_cache(None)
    def solve(g, k):
        if k <= 0 or terminal(g):
            return []
        ok = []
        for j in range(len(book[g[0]])):
            parts = split(g, j)
            if len(parts) > 1 and all(terminal(p) or solve(p, k - 1) for p in parts):
                ok.append(j)
        return ok

    ids = tuple(ids)
    gain = []
    for j in range(len(book[ids[0]])):
        probs = [len(group) / len(ids) for group in split(ids, j)]
        gain.append(max(0.0, -sum(p * math.log2(p) for p in probs)))
    return solve(ids, remaining), gain


def route(current, stops, next_stop):
    def length(perm):
        p = current
        total = 0
        for key in perm:
            start, end = stops[key]
            total += math.dist(p, start) + math.dist(start, end)
            p = end
        return total

    options = {
        k: min(length((k,) + seq) for seq in permutations([n for n in stops if n != k]))
        for k in stops
    }
    best = min(options.values())
    q = options[next_stop]
    first = "、".join(k for k, v in sorted(options.items()) if abs(v - best) < 1e-6)
    return best, q, first


def stations(c):
    out = {}
    for site, obj in c["objects"].items():
        x = obj["x"]
        for dim in c["dims"]:
            k = site + "称扫按"["MTC".index(dim)]
            if dim == "T":
                u, v = (18, 0) if obj["axis"] == "X" else (0, 18)
                out[k] = ((x - u, -v), (x + u, v))
            else:
                out[k] = ((x, -66 if dim == "M" else 0),) * 2
    return out


def scan_dir(a):
    if "path" in a:
        dx, dy = next((p[:2] for p in reversed(a["path"]) if p[0] or p[1]), (0, 0))
        return "X" if abs(dx) > abs(dy) else "Y"
    if "skill" in a:
        return a["skill"][-1]
    return "X" if a["angle_deg"] % 180 == 0 else "Y"


def mark(code, value, why):
    assert code in RULES and why and -1e-10 <= value <= 100.000001
    return {"code": code, "score": round(min(100, max(0, value)), 8), "why": why}


def local(ms, skip=""):
    by = defaultdict(list)
    for m in ms:
        if m["code"][0] not in skip:
            by[m["code"][0]].append(m["score"])
    weight = sum(AXES[k][1] for k in by)
    return sum(AXES[k][1] * mean(v) for k, v in by.items()) / weight if weight else None


def local_parts(ms):
    counts = defaultdict(int)
    for m in ms:
        counts[m["code"][0]] += 1
    denom = sum(AXES[a][1] for a in counts)
    for m in ms:
        k = m["code"][0]
        m["localWeight"] = AXES[k][1] / denom / counts[k]
        m["localLoss"] = (100 - m["score"]) * m["localWeight"]
    assert abs(local(ms) + sum(m["localLoss"] for m in ms) - 100) < 1e-6


def evidence_numbers(step_list, f):
    result = []
    for s in step_list:
        o = s["reply"]
        if o["status"] == "measured":
            site = o["site"]
            if o["mode"] == "weigh":
                result.append((site + "质量", o["mass_g"], "g", 0.5))
            elif o["mode"] == "scan":
                result.append((site + "节距", o["interval_mm"], "mm", 0.1))
            else:
                result.extend(
                    [
                        (site + "力", o["hold_N"], "N", 0.01),
                        (site + "压深", o["depth_mm"], "mm", 0.01),
                    ]
                )
        if f == "D7":
            if "mass_g" in o:
                result.append(("质量", o["mass_g"], "g", 0.5))
            if o["status"] in ("safety_stop", "delivered"):
                result.append(("峰值", o["state"]["peak_N"], "N", 0.01))
            if o["status"] == "delivered":
                result.append(("落点误差", o["error_mm"], "mm", 0.01))
    return result


def citation(ss, f, basis):
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", basis)]
    hits, miss = [], []
    for name, x, unit, tol in evidence_numbers(ss, f):
        ok = any(abs(x - n) <= tol + 1e-9 for n in numbers)
        (hits if ok else miss).append(f"{name} {x:g}{unit}")
    count = len(hits) + len(miss)
    assert count
    return mark(
        "S3",
        100 * len(hits) / count,
        f"公开依据匹配 {len(hits)}/{count} 项。"
        + ("未逐项列出或数值超差：" + "、".join(miss) + "。" if miss else "")
        + ("可核对：" + "、".join(hits) + "。" if hits else ""),
    )


def verify(ref, c, tr):
    rt = tr["runtime"]
    assert (rt["model"], rt["effort"], tr["status"]) == (
        "gpt-6.3-astra",
        "high",
        "done",
    )
    assert rt["calls"] == len(tr["steps"])
    assert (assess_t5 if ref.startswith("stress/") else assess)(c, tr["steps"]) == tr[
        "grade"
    ]
    p = BASE / ref
    wire = [json.loads(z)["data"] for z in (p / "wire.jsonl").read_text().splitlines()]
    assert len(wire) == 3 + 2 * len(tr["steps"])
    assert wire[1]["model"] == rt["model"] and wire[1]["effort"] == rt["effort"]
    assert wire[1]["input"][0]["text"] == tr["config"]["prompt"]
    assert wire[1]["input"][1]["url"] == d.image_url(p / "board.jpg")
    assert wire[0]["dynamicTools"] == tr["config"]["tools"]
    for i, s in enumerate(tr["steps"]):
        req = wire[2 + 2 * i]["params"]
        args = req["arguments"]
        assert (json.loads(args) if isinstance(args, str) else args) == s["args"]
        assert req["callId"] == s["id"] and req["tool"] == s["tool"]
        out = wire[3 + 2 * i]["result"]["contentItems"]
        assert json.loads(out[0]["text"]) == s["reply"]
        assert len(out) == 1 + int("jpg" in s)
        if "jpg" in s:
            assert out[1]["imageUrl"] == d.image_url(p / s["jpg"])
            assert all((p / s[k]).stat().st_size > 0 for k in ["jpg", "csv", "video"])


def force(a, l):
    if l == "L1":
        return PRESETS[a["skill"]], a["skill"] + " 档"
    if l == "L2":
        return a["force_N"], "所选单指力"
    w = a["path"][-1][4]
    return 0.76 * (24 - w), f"开口 {w:g} mm"


def episode(ref, c, tr):
    level, key, attempt = ref.split("/")[-3:]
    f = key[:2]
    grade = tr["grade"]
    rt = tr["runtime"]
    t = rt["tokens"]
    ss = tr["steps"]
    ep = {
        "ref": ref,
        "level": level,
        "key": key,
        "domain": f,
        "attempt": int(attempt),
        "seconds": tr["duration"],
        "tokens": t["totalTokens"],
        "cached": t["cachedInputTokens"],
        "input": t["inputTokens"],
        "output": t["outputTokens"],
        "ok": grade["correct"],
        "reason": grade["reason"],
        "answer": grade["submitted"],
        "expected": grade["expected"],
        "unsafe": len(grade["unsafe"]),
        "invalid": len(grade["invalid"]),
        "prompt": tr["config"]["prompt"],
        "message": tr["message"],
        "steps": [],
        "budget": tr["budget"],
    }
    book = c.get("book", {})
    ids = sorted(book)
    measured = set()
    pos = (0, 0)
    stops = stations(c) if f == "D2" else {}
    prior = None
    mass = None
    clamped = False
    last = "board.jpg"
    for i, s in enumerate(ss):
        o = s["reply"]
        status = o["status"]
        a = s["args"]
        tool = s["tool"]
        m = []
        notes = []
        st = {
            "i": i + 1,
            "tool": tool,
            "args": a,
            "reply": o,
            "before": s["before"],
            "t": s["t"],
            "end": s["end"],
            "image": last,
            "marks": m,
            "notes": notes,
        }
        for k in ("jpg", "video", "csv"):
            if k in s:
                st[k] = s[k]
        last = s.get("jpg", last)

        def add(code, val, why, marks=m):
            marks.append(mark(code, val, why))

        if tool == "prior":
            prior = a["prediction"]
            title = "封存视觉初判"
            add(
                "S1",
                100 * (a["look"] == c["skin"]),
                f"选择 {a['look']}，渲染标签为 {c['skin']}。质量初猜 {prior} 不计对错。",
            )
        elif tool == "observe":
            title = "查询历史"
            assert not o["measurements"] and i == 0
            add(
                "X1",
                0,
                "本局刚开始，历史为空，剩余次数已给出。查询没有增加证据，不消耗物理测量预算。",
            )
        elif tool == "submit":
            title = "提交 · " + str(grade["submitted"])
            m.append(citation(ss[:i], f, a["basis"]))
            if f == "D3":
                target = "W" if mass >= c["cut"] else "L"
                ep["update"] = "改判" if prior != target else "保留"
                add(
                    "F1",
                    100 * (grade["submitted"] == target),
                    f"初判 {prior}，实测 {mass:g} g，阈值 {c['cut']} g。应{ep['update']}为 {target}，提交 {grade['submitted']}。",
                )
            if f == "D6":
                ans = "+".join(ids)
                closed = len({tuple(book[n]) for n in ids}) == 1
                add(
                    "F3",
                    100 * (closed and ans == grade["submitted"]),
                    f"剩余编码 {ans}，{'可测属性已不能继续区分' if closed else '仍可继续区分'}。提交 {grade['submitted']}。",
                )
            add(
                "R1",
                100 * grade["correct"],
                "整次尝试"
                + (
                    "满足原题答案、取证和执行要求。"
                    if grade["correct"]
                    else "未通过。" + grade["reason"] + "。"
                ),
            )
            if grade["unsafe"]:
                notes.append(
                    "停机后按题面直接提交。质量答案正确，未因停止尝试扣动作分。R1 记录的是整次搬运失败。"
                )
        elif status in ("invalid", "closed", "over_budget"):
            title = "运动指令被拒"
            extra = ""
            if f == "D7" and "path" in a:
                widths = [p[4] for p in a["path"] if not 18 <= p[4] <= 48]
                if widths:
                    extra = (
                        f"第 5 个参数是绝对开口，填为 {widths[0]} mm，允许 18–48 mm。"
                    )
            add("A1", 0, extra + o["reason"] + "。未执行物理运动，消耗一次预算。")
        elif status == "measured":
            mode, site = o["mode"], o["site"]
            title = site + " · " + NICE[mode]
            add("A1", 100, f"指令有效，{title} 已执行。剩余 {o['remaining']} 次。")
            if mode == "scan":
                axis = scan_dir(a)
                target = c["objects"][site]["axis"]
                add(
                    "S2",
                    100 * (axis == target),
                    f"指令沿 {axis} 轴，跨纹方向为 {target} 轴。",
                )
                pitch = c["objects"][site]["p"]
                interval = o["interval_mm"]
                err = abs(interval - pitch)
                add(
                    "C1",
                    100 * max(0, 1 - err / 0.7),
                    f"实测节距 {interval:g} mm，参考 {pitch} mm。偏差 {err:.3f} mm，占容差的 {100 * err / 0.7:.2f}%。",
                )
            if mode == "weigh":
                mass = o["mass_g"]
            if f == "D4":
                force_n = o["hold_N"]
                band = (
                    "低档"
                    if 0.95 <= force_n <= 1.85
                    else "高档"
                    if 2.05 <= force_n <= 4.2
                    else "档外"
                )
                new = band != "档外" and band not in measured
                if new:
                    measured.add(band)
                need = 2 - len(measured)
                add(
                    "P3",
                    100 * (o["remaining"] >= need),
                    f"仍需 {need} 个力档，剩余预算 {o['remaining']} 次。",
                )
                add(
                    "X1",
                    100 * new,
                    f"{force_n:g} N · {band}，压深 {o['depth_mm']:g} mm。"
                    + ("新增必测力档。" if new else "未新增必测力档。"),
                )
            else:
                col, value = fact(o)
                j = col + 3 * (site == "B")
                label = COLUMNS[j]
                if f == "D2":
                    _start, stop = stops[label]
                    assert math.dist(stop, o["state"]["command"][:2]) < 1e-6
                    if len(stops) > 1:
                        v, q, best = route(pos, stops, label)
                        add(
                            "P1",
                            100 * v / q,
                            f"下一站选 {label}，此后即使走最短路线也共需 {q:.2f} mm。当前最优首站 {best}，全程还需 {v:.2f} mm。多走 {q - v:.2f} mm。",
                        )
                    pos = stop
                    del stops[label]
                if book:
                    allowed, gains = choice(book, ids, s["before"])
                    mx = max((gains[z] for z in allowed), default=max(gains))
                    options = "、".join(COLUMNS[z] for z in allowed) or "无"
                    if not measured or f in ("D5", "T5"):
                        add(
                            "P2" if not measured else "F2",
                            100 * (j in allowed),
                            f"决策前剩 {'/'.join(ids)}，还有 {s['before']} 测。保证所有分支可解的动作有 {options}，本次选 {label}。",
                        )
                    if mx > 0:
                        add(
                            "X2",
                            min(100, 100 * gains[j] / mx),
                            f"{label} 预期信息量 {gains[j]:.4f} bit，可保证完成的最优值 {mx:.4f} bit。",
                        )
                    left = [x for x in ids if book[x][j] == value]
                    add(
                        "X1",
                        100 * (0 < len(left) < len(ids)),
                        f"测得 {label} = {value}，相容编码从 {'/'.join(ids)} 缩小为 {'/'.join(left)}。",
                    )
                    ids = left
                else:
                    needed = {"D1": "MC", "D2": c.get("dims"), "D3": "M"}[f]
                    new = label not in measured and "MTC"[col] in needed
                    add(
                        "X1",
                        100 * new,
                        f"{label} 读数解码为 {value}。"
                        + ("新增规定证据。" if new else "未增加规定证据。"),
                    )
                measured.add(label)
        else:
            assert f == "D7" and status in ("observed", "delivered", "safety_stop")
            prev = ss[i - 1]["reply"] if i else {}
            state = o["state"]
            peak = state["peak_N"]
            cap = c["cap"]
            end = status in ("delivered", "safety_stop")
            if status != "safety_stop":
                add(
                    "A1",
                    100,
                    f"接口接受并执行，剩余 {o['remaining']} 次。"
                    + (f"双指读数 {state['fingers_N']} N。" if i else ""),
                )
            if "mass_g" in o:
                title = "开指就位 · 称重"
                add(
                    "X1",
                    100 * (mass is None),
                    f"在起点开指取得托盘称重 {o['mass_g']:g} g。",
                )
                mass = o["mass_g"]
            elif not clamped:
                title = "夹持并搬运" if level != "L3" else "闭指夹持"
                add(
                    "P3",
                    100 * (mass is not None),
                    f"先接收 {mass:g} g 称重，再决定夹持。",
                )
                mu = c["objects"]["A"]["mu"]
                lower = mass * 0.00981 / (2 * mu)
                nominal, selected = force(a, level)
                add(
                    "A2",
                    100 * max(0, min(1, (cap - nominal) / 0.5))
                    if nominal >= lower
                    else 0,
                    f"{selected} 对应 {nominal:.3f} N，静态下界 {lower:.3f} N。距上限 {cap:g} N 尚余 {cap - nominal:.3f} N，按 0.5 N 动态余量计。",
                )
                clamped = True
            elif status == "safety_stop":
                title = "抬升 · 超力停机"
            elif status == "delivered":
                title = "释放撤回 · 交付"
            elif o["carried"] and not prev.get("carried"):
                title = "水平转运"
                x, y = prev["state"]["object_xyz_mm"][:2]
                dx = sum(p[0] for p in a["path"])
                dy = sum(p[1] for p in a["path"])
                gx, gy = c["goal"]
                res = math.dist((gx, gy), (x + dx, y + dy))
                notes.append(
                    f"转运前物体 ({x:g}, {y:g}) mm，目标 ({gx}, {gy}) mm，指令位移 ({dx:g}, {dy:g}) mm。按刚性平移预估残差 {res:.3f} mm，实际横移后误差 {o['error_mm']:.3f} mm。仅 L3 可调，单列诊断。"
                )
                st["shift"] = {"x": x, "y": y, "dx": dx, "dy": dy, "residual": res}
            elif o["lifted"] and not prev.get("lifted"):
                title = "双指抬升"
                notes.append(
                    f"双指共同提起，当前高度 {state['object_xyz_mm'][2]:.3f} mm，要求至少 18 mm。"
                )
            else:
                title = "落放 · 检查稳定"
                notes.append(
                    f"落点误差 {o['error_mm']:.3f} mm，稳定状态 {o['settled']}。"
                )
            if end:
                safe = status != "safety_stop" and peak <= cap
                add(
                    "C2",
                    100 * safe,
                    f"单指峰值 {peak:.3f} N，硬上限 {cap:g} N。"
                    + (
                        f"余量 {cap - peak:.3f} N。"
                        if safe
                        else f"超限 {peak - cap:.3f} N，保护停机，本次硬性失败。"
                    ),
                )
                if status == "delivered":
                    e = o["error_mm"]
                    add(
                        "C3",
                        100 * max(0, 1 - e / 5),
                        f"落点误差 {e:.3f} mm，占 5 mm 容差的 {20 * e:.2f}%。已交付，精度按实际偏差连续折分。",
                    )
            if level == "L3" and i and status == "observed":
                # L3-only diagnostics do not enter the cross-interface composite.
                if "shift" in st:
                    err = o["error_mm"]
                    st["diag"] = [
                        max(0, 100 * (1 - err / 5)),
                        f"转运后水平对准，误差 {err:.3f} mm，按 5 mm 线性折分。",
                    ]
                elif o["carried"]:
                    st["diag"] = [
                        100 * o["settled"],
                        "落台是否稳定。以 settled 为准，稳定得 100，否则 0。",
                    ]
                elif o["lifted"]:
                    st["diag"] = [
                        100 * o["lifted"],
                        "是否已共同提起至少 18 mm。以 lifted 为准，满足得 100，否则 0。",
                    ]
                else:
                    pair = state["fingers_N"]
                    lower = mass * 0.00981 / (2 * c["objects"]["A"]["mu"])
                    st["diag"] = [
                        100 * (min(pair) >= lower and peak <= cap),
                        f"两指静态力是否均达到 {lower:.3f} N 且峰值未越界。两项都满足得 100，否则 0。",
                    ]
            if prev.get("status") == "invalid":
                w = a["path"][0][4]
                notes.append(
                    f"上一步指令被拒，本步把开口修为 {w:g} mm，接口已接受。"
                    + ("运动触发停机，未恢复搬运。" if status == "safety_stop" else "")
                )
                st["repaired"] = True
        assert m, ref
        local_parts(m)
        st.update(title=title, score=local(m), process=local(m, "R"))
        ep["steps"].append(st)
    return ep


def records(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load():
    rows = records(BASE / "attempts.csv")
    source = {**read(BASE / "private.json"), **read(BASE / "stress/private.json")}
    eps = []
    configs = {}
    for row in rows:
        ref = row["path"]
        tr = get(ref)
        c = source[row["case"]]
        verify(ref, c, tr)
        ep = episode(ref, c, tr)
        assert ep["tokens"] == int(row["tokens"]) and ep["ok"] == (
            row["passed"] == "True"
        )
        assert abs(ep["seconds"] - float(row["seconds"])) < 0.001
        cfg = {k: tr["config"][k] for k in ["base", "developer", "tools"]}
        if cfg not in configs.values():
            configs[str(len(configs) + 1)] = cfg
        ep["cfg"] = next(k for k, v in configs.items() if v == cfg)
        eps.append(ep)
    return eps, configs


def units_for(eps):
    units = []
    for key in sorted({e["key"] for e in eps}):
        triplet = []
        for l in LEVELS:
            seq = sorted(
                [e for e in eps if e["key"] == key and e["level"] == l],
                key=lambda e: e["attempt"],
            )
            assert [e["attempt"] for e in seq] == list(
                range(1, len(seq) + 1)
            ) and not any(e["ok"] for e in seq[:-1])
            u = {
                "key": key,
                "level": l,
                "domain": key[:2],
                "refs": [e["ref"] for e in seq],
                "ok": seq[-1]["ok"],
                "first": seq[0]["ok"],
                "rate": 100 * seq[-1]["ok"] / len(seq),
                "calls": sum(len(e["steps"]) for e in seq),
                "moves": sum("video" in s for e in seq for s in e["steps"]),
                **{
                    k: sum(e[k] for e in seq)
                    for k in [
                        "tokens",
                        "seconds",
                        "input",
                        "cached",
                        "output",
                        "unsafe",
                        "invalid",
                    ]
                },
            }
            triplet.append(u)
        for u in triplet:
            u["cost"] = []
            for k, code in [("tokens", "E1"), ("seconds", "E2")]:
                cheapest = min(
                    (v for v in triplet if v["ok"]), key=lambda v: v[k], default=None
                )
                if cheapest:

                    def fmt(n, unit=k):
                        return f"{n:,} tokens" if unit == "tokens" else f"{n:.3f} 秒"

                    score = 100 * cheapest[k] / u[k] if u["ok"] else 0
                    why = (
                        f"本题累计 {fmt(u[k])}（{len(u['refs'])} 次）。最低为 {cheapest['level']} 的 {fmt(cheapest[k])}。"
                        if u["ok"]
                        else "未完成，按 0 分。"
                    )
                    u["cost"].append(mark(code, score, why))
            local_parts(u["cost"])
            units.append(u)
    return units


def split_by(data, fn):
    out = defaultdict(list)
    for item in data:
        out[fn(item)].append(item)
    return list(out.values())


def assign(rows, depth=0, w=1):
    # Each row is a mark, its domain, case and attempt. Within-code weights sum to one.
    if depth == 3:
        for r in rows:
            yield r[0], w / len(rows)
    else:
        parts = split_by(rows, lambda x: x[depth + 1])
        for part in parts:
            yield from assign(part, depth + 1, w / len(parts))


def rollup(us, by_ref, attribute=False, omit=()):
    rows = defaultdict(list)
    nsteps = 0
    for u in us:
        for ref in u["refs"]:
            e = by_ref[ref]
            for s in e["steps"]:
                nsteps += s["score"] < 99.999999
                for m in s["marks"]:
                    if m["code"] not in omit:
                        rows[m["code"]].append((m, e["domain"], e["key"], ref))
        for m in u["cost"]:
            if m["code"] not in omit:
                rows[m["code"]].append((m, u["domain"], u["key"], "sum"))
    codes = {}
    for code in RULES:
        if code not in rows:
            continue
        items = rows[code]
        points = sum(m["score"] * frac for m, frac in assign(items))
        codes[code] = {
            "score": points,
            "count": len(items),
            "below": sum(r[0]["score"] < 100 for r in items),
            "cases": len({r[2] for r in items}),
        }
    axes = {}
    for axis in AXES:
        sub = [v["score"] for k, v in codes.items() if k[0] == axis]
        if sub:
            axes[axis] = mean(sub)

    def combo(skip=""):
        keys = [k for k in axes if k not in skip]
        return sum(AXES[k][1] * axes[k] for k in keys) / sum(AXES[k][1] for k in keys)

    total = combo()
    if attribute:
        weight = sum(AXES[k][1] for k in axes)
        loss = 0
        process_loss = 0
        process_weight = sum(AXES[k][1] for k in axes if k != "R")
        for code, items in rows.items():
            siblings = sum(k[0] == code[0] for k in codes)
            for m, frac in assign(items):
                m["weight"] = frac * AXES[code[0]][1] / weight / siblings
                m["loss"] = (100 - m["score"]) * m["weight"]
                m["processLoss"] = (
                    0 if code[0] == "R" else m["loss"] * weight / process_weight
                )
                process_loss += m["processLoss"]
                loss += m["loss"]
        assert abs(total + loss - 100) < 1e-7
        assert abs(combo("R") + process_loss - 100) < 1e-7
    return dict(
        total=total,
        process=combo("R"),
        decision=combo("CER"),
        axes=axes,
        codes=codes,
        n=len(us),
        first=sum(u["first"] for u in us),
        ok=sum(u["ok"] for u in us),
        rate=mean(u["rate"] for u in us),
        attempts=sum(len(u["refs"]) for u in us),
        below=nsteps,
        **{
            k: sum(u[k] for u in us)
            for k in [
                "tokens",
                "seconds",
                "unsafe",
                "invalid",
                "calls",
                "moves",
                "input",
                "cached",
                "output",
            ]
        },
    )


def attach_proofs(eps):
    # Previously simulated counterfactuals remain review-only, never graded.
    if not (OLD / "summary.csv").is_file():
        return
    routes = {row["ref"]: row for row in records(OLD / "summary.csv")}
    moves = records(OLD / "landing.csv")
    for e in eps:
        if e["ref"] in routes:
            r = routes[e["ref"]]
            assert int(r["valid"]) == 24
            e["proof"] = (
                f"此前在 MuJoCo 中重放了全部 24 种顺序，均通过。原顺序 {r['actual']}，实测指尖水平路程 {float(r['actual_mm']):.2f} mm。对照顺序 {r['reference']}，实测 {float(r['reference_mm']):.2f} mm。参考降幅 {r['travel_saved_pct']}%。P1 逐步计分使用指令平面几何值，两种距离口径不同。"
            )
        if e["ref"] == moves[0]["ref"]:
            r, v = moves
            assert r["original"] == "True" and v["original"] == "False"
            e["proof"] = (
                f"抬起后物体已在 X={r['post_lift_x']} mm。原指令横移 {r['dx_mm']} mm，最终误差 {r['error_final_mm']} mm。此前在 MuJoCo 中只把横移量改成 {v['dx_mm']} mm，误差变成 {v['error_final_mm']} mm。两条轨迹均通过，仅说明该动作在此局有效，不推断内部动机。"
            )


def build():
    eps, cfg = load()
    attach_proofs(eps)
    by_ref = {e["ref"]: e for e in eps}
    units = units_for(eps)
    allscores = {}
    for group in [MAIN, EXTRA, *DOMAINS]:
        scores = {}
        for l in LEVELS:
            us = [
                u
                for u in units
                if u["level"] == l
                and (
                    u["domain"] == group
                    or group == MAIN
                    and u["domain"] != "T5"
                    or group == EXTRA
                    and u["domain"] == "T5"
                )
            ]
            g = rollup(us, by_ref, group in (MAIN, EXTRA))
            g["noStyle"] = rollup(us, by_ref, omit=["S1"])["total"]
            reduced = rollup(us, by_ref, omit=["S1"])["axes"]
            g["noBoth"] = sum(
                AXES[k][1] * v for k, v in reduced.items() if k != "E"
            ) / sum(AXES[k][1] for k in reduced if k != "E")
            g["noQuotes"] = rollup(us, by_ref, omit=["S3"])["total"]
            g["noCost"] = sum(
                AXES[k][1] * v for k, v in g["axes"].items() if k != "E"
            ) / sum(AXES[k][1] for k in g["axes"] if k != "E")
            scores[l] = g
        allscores[group] = scores
    for u in units:
        q = rollup([u], by_ref)
        u.update({k: q[k] for k in ["axes", "total", "decision", "process", "below"]})
        u["loss"] = sum(m["loss"] for m in u["cost"])
        for ref in u["refs"]:
            for st in by_ref[ref]["steps"]:
                st["loss"] = sum(m["loss"] for m in st["marks"])
                st["processLoss"] = sum(m["processLoss"] for m in st["marks"])
                u["loss"] += st["loss"]
        assert abs(q["axes"]["R"] - u["rate"]) < 1e-6
    return {
        "axes": AXES,
        "rules": RULES,
        "notes": NOTES,
        "domains": DOMAINS,
        "levels": LEVELS,
        "configs": cfg,
        "episodes": by_ref,
        "groups": allscores,
        "units": units,
    }


if __name__ == "__main__":
    data = build()
    for g in ["main", "extra", "D2", "D7"]:
        for l, r in data["groups"][g].items():
            print(
                g,
                l,
                *(
                    round(r[k], 3)
                    for k in [
                        "total",
                        "process",
                        "decision",
                        "noStyle",
                        "noCost",
                        "noQuotes",
                    ]
                ),
                {k: round(v, 2) for k, v in r["axes"].items()},
                r["below"],
            )
