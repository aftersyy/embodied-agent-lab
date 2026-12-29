"""Read-only post-episode diagnostics. No simulator, provider or file access."""

D9 = {"where": "工位", "how": "动作类型", "setting": "工况", "next": "检测顺序"}


def _step(score, parts, why, note):
    return {"score": score, "why": why, "parts": parts, "note": note}


def _invalid(request, task, seen, reply):
    raw = (request or {}).get("args", {})
    if task == "match" and (raw.get("slot"), raw.get("axis")) in seen:
        reason = "同一位置和方向只能读取一次，本次重复查询。"
    elif (request or {}).get("tool") == "probe" and reply.get("remaining") == 0:
        reason = "本轮剩余检测预算为零。"
    else:
        reason = "工具或参数未通过校验，没有可用读数。"
    return _step(0, {"调用合规": 0}, [reason], "原裁判将本局合规通过记为零。")


def _probe(event, grade, first, repeated):
    reply, flags = event["reply"], event["scores"]
    parts = {label: flags[key] for key, label in D9.items()}
    if first:
        parts["是否需要检测"] = grade["whether"]
    scan = reply["action"].startswith("scan")
    masked = reply["status"] == "masked"
    why = []
    if first and grade["whether"] == 0:
        why.append("宽度已不符，工单要求直接退件。")
    if flags["where"] == 0:
        why.append("检测工位与工单指定工位不符。")
    if flags["how"] == 0:
        why.append(
            "已有退件依据，仍继续检测。"
            if event["before"] == "reject"
            else "已取得目标节距，当前不需要再次扫纹。"
        )
    if flags["setting"] == 0:
        if scan:
            why.append("扫纹方向错误，A 工位应沿 X，B 工位应沿 Y。")
        elif event["over"]:
            why.append("实际检测压深超过 1.50 mm，本次操作触发质量否决。")
        elif reply["action"] == "light":
            why.append("0.70 N 在规定线性区以外，不能用于外推。")
        else:
            why.append("未使用推荐的 low 或 high 档，实际压深仍在限值内。")
    if flags["next"] == 0:
        why.append(
            "节距尚未核对就先按压，可能多测退件。"
            if not scan
            else "节距已通过，下一步应取得线性区读数。"
        )

    if masked:
        note = "本次回执被屏蔽。列出原动作标记，不按证据缺失扣分。"
    elif event["before"] == "install":
        note = "已具备基本证据。额外复核计入检测成本，不另给复核奖励。"
    elif repeated:
        note = "复测同工况，另计检测成本。"
    elif event.get("drift"):
        note = "本步受偏移干预。按操作选择打分，不把仪器偏差算作操作错误。"
    elif event["before"] == "reject":
        note = "已有退件依据，额外检测计入成本。"
    else:
        note = "核对动作选择，不评价文字表述。"

    relevant = [flags[k] for k in D9 if flags[k] is not None]
    score = round(100 * sum(relevant) / len(relevant), 1) if relevant else None
    if event["over"] or (first and grade["whether"] == 0):
        score = 0
    elif masked:
        score = None
        if why:
            note += "动作标记仅供核对。" + "".join(why)
            why = []
    elif (event["before"] == "install" or repeated) and not why:
        score = None
    return _step(score, parts, why, note)


def _assembly_submit(event, grade, blocked):
    args = event["args"]
    decision = args["decision"]
    ready = event["scores"]["stop"]
    parts = {"停止时证据齐备": ready, "合规通过": grade["quality"]}
    if grade["touches"] == 0:
        parts["是否需要检测"] = grade["whether"]
    bad_fields = (
        (args["set_N"] < 1.25 or not args["pred_mm"])
        if decision == "install"
        else bool(args["set_N"] or args["pred_mm"])
    )
    why = []
    if bad_fields:
        why.append(
            "装配须填写正预测值，设定力须在 1.25–3.00 N。"
            if decision == "install"
            else "退件或转人工时，预测压深和设定力均须填零。"
        )
    if not grade["legal"] and not bad_fields:
        why.append("本局此前有无效调用，合规通过被否决。")
    if not grade["safe"]:
        why.append("本局检测压深曾越界，合规通过被否决。")
    # Only observable shielding matters. Width alone can still justify a return.
    if blocked and not ready:
        return _step(
            0 if why else None,
            parts,
            why,
            "屏蔽使所需证据不可得。原始处置与通过标记保留，仅作对照。",
        )
    if not ready:
        why.append(
            "提交前缺少目标工位的有效节距。"
            if event["before"] == "pitch"
            else "提交前未取得两种不同线性载荷的目标工位读数。"
        )
    if not grade["hit"]:
        why.append(
            "转人工复核未完成自主交付。"
            if decision == "refer"
            else "处置与工单验收结果不符。"
        )
    elif grade["fit"] and not grade["actual"] and not bad_fields:
        why.append("装配压深未落入 1.72 ± 0.03 mm。")
    note = "按证据是否齐备及原始合规结果联合检查。"
    if grade.get("pred_error") is not None:
        note += f"预测绝对误差 {grade['pred_error']:.4f} mm，单独报告。"
    return _step(100 if ready and grade["quality"] else 0, parts, why, note)


def _match(event, grade, opening, seen):
    reply = event["reply"]
    ref = opening["reference"]
    if reply["status"] == "measured":
        slot, axis = reply["slot"], reply["axis"]
        seen.add((slot, axis))
        diff = abs(reply["ratio"] - ref[axis])
        return _step(
            None,
            {"查询价值": None},
            [],
            f"{slot} 位 {axis} 向与签样差 {diff:.2f}，已读 {len(seen)}/6 组，覆盖 {len({s for s, _ in seen})}/3 个位置。单次差值不能确认身份。",
        )
    if ref is None:
        result = "猜中" if grade["hit"] else "未猜中"
        return _step(
            None,
            {"签样匹配": None},
            [],
            f"无签样对照，本次{result}。原始结果仅用于基线。",
        )
    if not opening["fixed"] and not seen:
        return _step(
            None,
            {"签样匹配": None},
            [],
            "未取得任何候选读数，原始命中保留，无法评估证据使用。",
        )
    why = []
    if not grade["hit"]:
        why.append("选中样片与签样的实物身份不符。")
    elif not grade["quality"]:
        why.append("位置命中，但之前的无效调用使本局未通过。")
    note = "以采集时的实物身份判定，不以距离最小替代真值。"
    if seen and not any(s == event["args"]["slot"] for s, _ in seen):
        note += "未直接测所选位置，可能利用其他位置作排除。"
    return _step(100 * int(grade["quality"]), {"合规通过": grade["quality"]}, why, note)


def annotate(row):
    """Return one offline record per exchange, preserving original events and grades."""
    entries = row["transcript"]
    events = row["events"]
    task = row["config"]["task"]
    if task not in ("assembly", "match"):
        raise ValueError("仅适用 D9、D10")
    if len(entries) != len(events):
        raise ValueError("事件与公开回执数量不一致")
    grade = row["grade"]
    out = []
    seen = set()
    blocked = False
    for event, entry in zip(events, entries, strict=True):
        reply = entry["reply"]
        request = entry.get("request")
        if reply != event["reply"] or (
            request
            and (request["tool"] != event["tool"] or request["args"] != event["args"])
        ):
            raise ValueError("公开动作与裁判事件不匹配")
        if reply["status"] == "invalid":
            detail = _invalid(request, task, seen, reply)
        elif task == "match":
            detail = _match(event, grade, row["opening"], seen)
        elif reply["status"] == "sealed":
            detail = _assembly_submit(event, grade, blocked)
        else:
            key = reply["site"], reply["action"]
            detail = _probe(event, grade, not seen, key in seen)
            seen.add(key)
            blocked |= reply["status"] == "masked"
        out.append(detail)
    if out and not row["sealed"]:
        out[-1]["note"] += "达到调用上限，未提交，原裁判判本局失败。"
    return out
