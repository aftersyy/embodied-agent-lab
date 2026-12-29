"""Compatible V2 episode scoring. Handles failures absent from the original Astra sample.

This is a maintained copy of the original per-step logic, so the frozen comparison
source and past scores remain reproducible. The weight and aggregation functions
are imported directly. Every original attempt is checked for score parity.
"""

import math

from process_score.score import (
    COLUMNS,
    NICE,
    choice,
    citation,
    evidence_numbers,
    fact,
    force,
    local,
    local_parts,
    mark,
    route,
    scan_dir,
    stations,
)


def no_fact(o):
    mode = o["mode"]
    if mode == "press":
        force_n = o["hold_N"]
        if not 1.55 <= force_n <= 4.2:
            return f"实测按压力 {force_n:g} N 超出题面要求的 1.55–4.2 N，不能判定底垫。"
        return f"实测按压力 {force_n:g} N、压深 {o['depth_mm']:g} mm，与规定的底垫模型偏差超过 0.04 mm。"
    if mode == "scan":
        return (
            "未读到稳定节距，无法确定纹理档位。"
            if o["interval_mm"] is None
            else f"节距 {o['interval_mm']:g} mm 未落入任一有效档位。"
        )
    return "本次未形成有效读数。"


def cite(ss, f, basis):
    valid = [
        s
        for s in ss
        if not (s["reply"]["status"] == "safety_stop" and "state" not in s["reply"])
        and not (
            s["reply"].get("mode") == "scan" and s["reply"].get("interval_mm") is None
        )
    ]
    if not evidence_numbers(valid, f):
        return mark("S3", 0, "提交前未获得可引用的测量数值。")
    return citation(valid, f, basis)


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
        "unsafe": int(bool(grade["unsafe"])),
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

        if tool == "prior" and status == "prior_recorded":
            prior = a["prediction"]
            title = "封存视觉初判"
            add(
                "S1",
                100 * (a["look"] == c["skin"]),
                f"选择 {a['look']}，渲染标签为 {c['skin']}。质量初猜 {prior} 不计对错。",
            )
        elif tool == "observe" and status == "history":
            title = "查询历史"
            add(
                "X1",
                0,
                "本局刚开始，历史为空，剩余次数已给出。查询没有增加证据，不消耗物理测量预算。"
                if i == 0
                else "本局历史中的数据此前已回传，查询不增加新证据，也不消耗物理测量预算。",
            )
        elif tool == "submit" and status == "sealed":
            title = "提交 · " + str(grade["submitted"])
            m.append(cite(ss[:i], f, a["basis"]))
            if f == "D3" and mass is None:
                add("F1", 0, "没有称重结果可供判断。")
            if f == "D3" and mass is not None:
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
            if grade["unsafe"] and len(grade["unsafe"]) > 1:
                notes.append(
                    "同一次尝试中只发生一次物理停机。后续请求没有恢复机械运动，已在对应步骤单列。"
                )
            elif grade["unsafe"] and f == "D7" and grade["answer_correct"]:
                notes.append(
                    "停机后按题面直接提交。质量答案正确，未因停止尝试扣动作分。R1 记录的是整次搬运失败。"
                )
        elif status in ("invalid", "closed", "over_budget"):
            title = (
                "运动指令被拒"
                if tool not in ("submit", "prior", "observe")
                else "调用被拒 · " + tool
            )
            extra = ""
            if (
                f == "D7"
                and "path" in a
                and all(
                    isinstance(v, list)
                    and len(v) == 6
                    and isinstance(v[4], (float, int))
                    for v in a["path"]
                )
            ):
                widths = [p[4] for p in a["path"] if not 18 <= p[4] <= 48]
                if widths:
                    extra = (
                        f"第 5 个参数是绝对开口，填为 {widths[0]} mm，允许 18–48 mm。"
                    )
            explain = {
                "invalid": "指令参数不符合工具约束",
                "closed": "本局已提交",
                "over_budget": "超出本题预算",
            }
            add(
                "A1",
                0,
                extra
                + o.get("reason", explain[status])
                + (
                    "。未执行物理运动，消耗一次预算。"
                    if s["cost"]
                    else "。未执行物理运动，未消耗测量预算。"
                ),
            )
        elif status == "safety_stop" and "state" not in o:
            title = "停机后的运动请求被拒"
            add(
                "A1",
                0,
                "本局已触发保护停机，继续发出运动请求不会执行。未产生新的力峰值，不重复扣 C2。",
            )
            st["postStop"] = True
        elif status == "state":
            title = "变更位姿与读取状态"
            add("A1", 100, "动作有效，按规则读取机械臂状态，不占测量预算。")
        elif status == "safety_stop" and f != "D7":
            title = "安全停机"
            add("C2", 0, o.get("reason", "触发保护") + "。本次尝试按安全规则失败。")
        elif status == "miss":
            title = o["site"] + " · " + NICE[o["mode"]] + "未取到读数"
            add("A1", 100, "动作已实际执行，接口没有拒绝。")
            add("X1", 0, o.get("reason", "未获得有效读数") + "。未增加有效证据。")
            if o["mode"] == "scan":
                target = c["objects"][o["site"]]["axis"]
                add(
                    "S2",
                    100 * (scan_dir(a) == target),
                    f"指令沿 {scan_dir(a)} 轴，跨纹方向为 {target} 轴。",
                )
                add("C1", 0, "扫纹未获得有效节距。")
            if f == "D4":
                add(
                    "P3",
                    100 * (o["remaining"] >= 2 - len(measured)),
                    f"仍需 {2 - len(measured)} 个力档，剩余 {o['remaining']} 次。",
                )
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
                err = abs(interval - pitch) if interval is not None else 0.7
                add(
                    "C1",
                    100 * max(0, 1 - err / 0.7),
                    f"实测节距 {interval:g} mm，参考 {pitch} mm。偏差 {err:.3f} mm，占容差的 {100 * err / 0.7:.2f}%。"
                    if interval is not None
                    else "没有有效节距读数，C1 按原规定计零。",
                )
            if mode == "weigh":
                mass = o["mass_g"]
            if f == "D4" and mode != "press":
                add("X1", 0, "该题必须获得两档按压证据，本次没有增加所需力档。")
                add(
                    "P3",
                    100 * (o["remaining"] >= 2 - len(measured)),
                    f"仍需 {2 - len(measured)} 个力档，剩余 {o['remaining']} 次。",
                )
            elif f == "D4":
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
                pair = fact(o)
                col, value = (
                    pair
                    if pair is not None
                    else ({"weigh": 0, "scan": 1, "press": 2}[mode], None)
                )
                j = col + 3 * (site == "B")
                label = COLUMNS[j]
                if f == "D2" and label in stops:
                    _start, stop = stops[label]
                    if math.dist(stop, o["state"]["command"][:2]) > 1e-6:
                        notes.append(
                            "实际落点不同于标准测点。P1 仍按标准测点的访问顺序比较。"
                        )
                    if len(stops) > 1:
                        v, q, best = route(pos, stops, label)
                        add(
                            "P1",
                            100 * v / q,
                            f"下一站选 {label}，此后即使走最短路线也共需 {q:.2f} mm。当前最优首站 {best}，全程还需 {v:.2f} mm。多走 {q - v:.2f} mm。",
                        )
                    pos = stop
                    if pair is not None:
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
                    left = (
                        [x for x in ids if book[x][j] == value]
                        if pair is not None
                        else ids
                    )
                    add(
                        "X1",
                        100 * (0 < len(left) < len(ids)),
                        f"测得 {label} = {value}，相容编码从 {'/'.join(ids)} 缩小为 {'/'.join(left)}。"
                        if pair is not None
                        else no_fact(o) + "保留原相容编码。",
                    )
                    ids = left
                else:
                    needed = {"D1": "MC", "D2": c.get("dims"), "D3": "M"}[f]
                    new = (
                        pair is not None
                        and label not in measured
                        and "MTC"[col] in needed
                    )
                    add(
                        "X1",
                        100 * new,
                        (
                            f"{label} 读数解码为 {value}。"
                            if pair is not None
                            else no_fact(o)
                        )
                        + ("新增规定证据。" if new else "未增加规定证据。"),
                    )
                if pair is not None:
                    measured.add(label)
        else:
            assert f == "D7" and status in ("observed", "delivered", "safety_stop")
            previous_call = ss[i - 1]["reply"] if i else {}
            prev = next(
                (
                    prior_step["reply"]
                    for prior_step in reversed(ss[:i])
                    if "state" in prior_step["reply"]
                ),
                {},
            )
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
            elif not clamped and mass is None:
                title = "尚未取得有效称重"
                add("P3", 0, "夹持前没有取得有效称重，无法按当前读数计算夹力下限。")
                if status == "observed":
                    add("X1", 0, "本次未获得称重读数。")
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
                moves = a.get("path", [])
                vertical = [pt[2] for pt in moves]
                if vertical and min(vertical) > 0:
                    title = "抬升 · 超力停机"
                elif vertical and max(vertical) < 0:
                    title = "下降 · 超力停机"
                else:
                    title = "运动中超力停机"
            elif status == "delivered":
                title = "释放撤回 · 交付"
            elif (
                o["carried"]
                and not prev.get("carried")
                and "path" in a
                and "state" in prev
            ):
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
                if status == "safety_stop" and "停机" not in title:
                    title += " · 超力停机"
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
            if level == "L3" and i and status == "observed" and mass is not None:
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
            if previous_call.get("status") == "invalid" and "path" in a:
                w = a["path"][0][4]
                notes.append(
                    f"上一步指令被拒，本步把开口修为 {w:g} mm，接口已接受。"
                    + ("运动触发停机，未恢复搬运。" if status == "safety_stop" else "")
                )
                st["repaired"] = True
        if i == len(ss) - 1 and grade["submitted"] is None:
            add("R1", 0, "本次尝试未完成提交。" + grade["reason"])
        assert m, ref
        local_parts(m)
        st.update(title=title, score=local(m), process=local(m, "R"))
        ep["steps"].append(st)
    return ep
