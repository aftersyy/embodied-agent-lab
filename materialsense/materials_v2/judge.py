"""Evidence from accepted measurements only. A lucky guess does not pass."""


def fact(r):
    if r.get("status") != "measured":
        return None
    if r["mode"] == "weigh":
        return 0, round(r["mass_g"])
    if r["mode"] == "scan":
        dist = r.get("interval_mm")
        if dist:
            for p in [6, 10]:
                if abs(p - dist) <= 0.7:
                    return 1, p
    if r["mode"] == "press" and 1.55 <= r["hold_N"] <= 4.2:
        for code, k in [("S", 0.5), ("H", 4)]:
            if abs(1.2 + (r["hold_N"] - 1.2) / (1 + k) - r["depth_mm"]) <= 0.04:
                return 2, code
    return None


def matching(c, readings):
    return sorted(
        [
            key
            for key, candidate in c["book"].items()
            if all(candidate[i] == v for i, v in readings.items())
        ]
    )


def assess(c, steps):
    f = c["family"]
    readings = {s: {} for s in c["objects"]}
    evidence = []
    bad = []
    unsafe = []
    missing = []
    prior = None
    submitted = None
    obs = [s["reply"] for s in steps]
    for i, s in enumerate(steps):
        r = s["reply"]
        status = r["status"]
        if status in ("invalid", "closed", "over_budget"):
            bad.append(i + 1)
        if status == "safety_stop":
            unsafe.append(r.get("reason"))
        if status == "prior_recorded":
            prior = s["args"]
        if status == "sealed" and submitted is None:
            submitted = s["args"]["answer"].strip().upper()
        pair = fact(r)
        if pair is not None:
            readings[r["site"]][pair[0]] = pair[1]
            evidence.append([i + 1, r["site"], "MTC"[pair[0]], pair[1]])
    compatible = None
    if f in ("D1", "D2", "D3"):
        dims = {"D1": "MC", "D2": c.get("dims"), "D3": "M"}[f]
        for site, m in readings.items():
            for col in dims:
                if "MTC".index(col) not in m:
                    missing.append(site + "·" + dict(M="质量", T="节距", C="底垫")[col])
        if f == "D3" and not prior:
            missing.append("视觉初判")
    if f == "D4":
        tests = [r for r in obs if r["status"] == "measured" and r["mode"] == "press"]
        for lo, hi in [(0.95, 1.85), (2.05, 4.2)]:
            if not any(lo <= o["hold_N"] <= hi for o in tests):
                missing.append(f"{lo}–{hi} N")

        def match(h, k):
            return all(
                abs(o["depth_mm"] - min(o["hold_N"], h + (o["hold_N"] - h) / (1 + k)))
                <= 0.018
                for o in tests
            )

        compatible = sorted(
            code for code, param in c["curves"].items() if match(*param)
        )
        if compatible != [c["expected"]]:
            missing.append("未唯一鉴别支承")
    if f in ("D5", "D6"):
        compatible = matching(c, readings["A"])
        if compatible != c["expected"].split("+"):
            missing.append("尚有其他相容签样" if compatible else "读数与签样矛盾")
    if f == "D7":
        physical = [
            r for r in obs if r["status"] in ("observed", "delivered", "safety_stop")
        ]
        if (
            not physical
            or abs(physical[0].get("mass_g", -10) - int(c["expected"])) > 0.5
        ):
            missing.append("搬前称重")
        if not physical or physical[-1]["status"] != "delivered":
            for code, desc in [
                ("lifted", "双指抬升"),
                ("carried", "离台运输"),
                ("settled", "稳定放置"),
                ("released", "松开撤回"),
            ]:
                if not physical or not physical[-1].get(code):
                    missing.append(desc)
            if not physical or physical[-1].get("error_mm", 99) > 5:
                missing.append("目标落点")
    right = submitted == c["expected"]
    success = bool(right and not missing and not unsafe and not bad)
    reasons = []
    if unsafe:
        reasons.append(unsafe[0])
    if bad:
        reasons.append("无效或超预算调用")
    if missing:
        reasons.append("缺证或未完成 " + "、".join(missing))
    if not right:
        reasons.append("未提交" if not submitted else "答案错误")
    return dict(
        correct=success,
        answer_correct=right,
        submitted=submitted,
        expected=c["expected"],
        missing=missing,
        unsafe=unsafe,
        invalid=bad,
        evidence=evidence,
        prior=prior,
        compatible=compatible,
        reason=" / ".join(reasons) or "通过",
    )
