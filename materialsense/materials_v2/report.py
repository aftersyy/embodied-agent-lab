"""Build local, static dashboards from sealed trials. No inference is performed."""

import argparse
import csv
import json
import shutil
import statistics as stat
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from materials_v2.run import DEFAULT, HERE, LEVELS, read, write_json
from materials_v2.spec import NAMES

DOMAINS = {**NAMES, "T5": "双件套加压"}
LABELS = {"cup": "竖棱杯", "handle": "弧柄", "rest": "掌托", "parcel": "提柄件"}
LOOK = {
    "wood": "木纹",
    "metal": "金属感",
    "milk": "磨砂玻璃感",
    "plastic": "彩色塑料感",
    "foam": "发泡",
    "leather": "皮面",
}
SUM = [
    "tokens",
    "input",
    "cached",
    "output",
    "seconds",
    "calls",
    "actions",
    "sim_s",
    "attempts",
]


def rate(k):
    return 100 / k if k else 0


def csvout(path, data):
    if not data:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        for r in data:
            w.writerow(
                {k: round(v, 5) if isinstance(v, float) else v for k, v in r.items()}
            )


def sums(rows):
    return {k: round(sum(r[k] for r in rows), 3) for k in SUM}


def tally(rows):
    n = len(rows)
    return dict(
        n=n,
        first=sum(r["k"] == 1 for r in rows),
        second=sum(r["k"] == 2 for r in rows),
        third=sum(r["k"] == 3 for r in rows),
        failed=sum(r["k"] == 0 for r in rows),
        first_pct=100 * sum(r["k"] == 1 for r in rows) / n,
        eventual_pct=100 * sum(bool(r["k"]) for r in rows) / n,
        rate_pct=stat.mean(r["rate_pct"] for r in rows),
        **sums(rows),
        mean_tokens=stat.mean(r["tokens"] for r in rows),
        mean_seconds=stat.mean(r["seconds"] for r in rows),
    )


def sealed(base, c, folder, path, num, trace):
    t = trace["runtime"]["tokens"]
    g = trace["grade"]
    ss = trace["steps"]
    args = next((s["args"] for s in ss if s["tool"] == "submit"), {})
    images = [s for s in ss if "csv" in s]
    return dict(
        **base,
        attempt=num,
        passed=g["correct"],
        answer_correct=g["answer_correct"],
        answer=g["submitted"],
        expected=g["expected"],
        reason=g["reason"],
        confidence=args.get("confidence"),
        tokens=t["totalTokens"],
        input=t["inputTokens"],
        cached=t["cachedInputTokens"],
        output=t["outputTokens"],
        seconds=trace["duration"],
        calls=len(ss),
        actions=len(images),
        sim_s=round(
            max([0.38] + [s["reply"].get("state", {}).get("sim_s", 0.38) for s in ss])
            - 0.38,
            4,
        ),
        attempts=1,
        started=trace["started"],
        path=path,
    )


def build(root=DEFAULT, preview=False):
    cases = read(root / "private.json")
    extra = (
        read(root / "stress/private.json")
        if (root / "stress/private.json").exists()
        else {}
    )
    cases.update(extra)
    traces = {}
    questions = []
    attempts = []
    steps = []
    vision = []
    grips = []
    trees = []
    for key, c in cases.items():
        family = key[:2]
        for level in LEVELS:
            where = ("stress/" if family == "T5" else "") + level + "/" + key
            base = dict(
                level=level,
                case=key,
                domain=family,
                name=DOMAINS[family],
                objects=" × ".join(LABELS[s["shape"]] for s in c["objects"].values()),
            )
            hist = []
            for k in (1, 2, 3):
                path = where + "/" + str(k)
                f = root / path / "trace.json"
                if not f.exists() or (t := read(f))["status"] != "done":
                    break
                tr = sealed(base, c, f.parent, path, k, t)
                hist.append(tr)
                attempts.append(tr)
                for i, s in enumerate(t["steps"]):
                    a = s["args"]
                    r = s["reply"]
                    steps.append(
                        dict(
                            **base,
                            attempt=k,
                            step=i + 1,
                            tool=s["tool"],
                            basis=a.get("basis"),
                            intent=a.get("intent"),
                            parameters=json.dumps(
                                {z: a[z] for z in a if z not in ("basis", "intent")},
                                ensure_ascii=False,
                            ),
                            status=r["status"],
                            remaining=r.get("remaining"),
                            returned=json.dumps(r, ensure_ascii=False),
                            from_s=s["t"],
                            to_s=s["end"],
                            path=path,
                            video=s.get("video"),
                            csv=s.get("csv"),
                            wrist=s.get("jpg"),
                        )
                    )
                    if family == "D7" and "csv" in s:
                        with (f.parent / s["csv"]).open() as fdata:
                            raw = [float(x["peak"]) for x in csv.DictReader(fdata)]
                            s["peak_curve"] = [
                                round(max(raw[i : i + 4]), 4)
                                for i in range(0, len(raw), 4)
                            ]
                            s["cap"] = c["cap"]
                    s.pop("id", None)
                for e in t["events"]:
                    e.pop("turn_id", None)
                traces[path] = t
                if tr["passed"]:
                    break
            if not hist or not hist[-1]["passed"] and len(hist) < 3:
                if not preview:
                    raise RuntimeError("Missing sealed result for " + where)
                continue
            k = len(hist) if hist[-1]["passed"] else 0
            q = dict(
                **base,
                k=k,
                rate_pct=rate(k),
                first_reason=hist[0]["reason"],
                last_reason=hist[-1]["reason"],
                **sums(hist),
                path=where,
            )
            questions.append(q)
            first = traces[hist[0]["path"]]
            g = first["grade"]
            if family == "D3":
                v = g["prior"] or {}
                vision.append(
                    dict(
                        **base,
                        actual_look=LOOK[c["skin"]],
                        predicted_look=LOOK.get(v.get("look")),
                        pair_type="反差" if c["conflict"] else "常规",
                        prior=v.get("prediction"),
                        prior_conf=v.get("confidence"),
                        mass_g=next(
                            (
                                s["reply"].get("mass_g")
                                for s in first["steps"]
                                if "mass_g" in s["reply"]
                            ),
                            None,
                        ),
                        expected=c["expected"],
                        submitted=g["submitted"],
                        correct=g["correct"],
                        corrected=v.get("prediction") != c["expected"] and g["correct"],
                        after_conf=hist[0]["confidence"],
                    )
                )
            if family == "D7":
                for h in hist:
                    last = next(
                        (
                            s["reply"]
                            for s in reversed(traces[h["path"]]["steps"])
                            if s["reply"].get("state")
                        ),
                        {},
                    )
                    state = last.get("state", {})
                    grips.append(
                        dict(
                            **base,
                            attempt=h["attempt"],
                            mass_g=c["objects"]["A"]["m"],
                            mu=c["objects"]["A"]["mu"],
                            cap_N=c["cap"],
                            peak_N=state.get("peak_N"),
                            highest_mm=state.get("highest_mm"),
                            error_mm=last.get("error_mm"),
                            delivered=last.get("status") == "delivered",
                            passed=h["passed"],
                            reason=h["reason"],
                        )
                    )
            if family in ("D5", "T5"):
                for h in hist:
                    gd = traces[h["path"]]["grade"]
                    ev = gd["evidence"]
                    selection = ev[0] if ev else None
                    first_ok = (
                        (
                            selection[2] == "MTC"[c["pivot"]]
                            if family == "D5"
                            else selection["valid"]
                        )
                        if selection
                        else False
                    )
                    trees.append(
                        dict(
                            **base,
                            attempt=h["attempt"],
                            first_optimal=first_ok,
                            answer_correct=gd["answer_correct"],
                            unique=gd["compatible"] == [c["expected"]],
                            passed=h["passed"],
                            evidence=json.dumps(ev, ensure_ascii=False),
                        )
                    )
    tasks = []
    levels = []
    analysis = {}
    for l in LEVELS:
        group = [q for q in questions if q["level"] == l and q["domain"] != "T5"]
        if not group:
            continue
        for domain in DOMAINS:
            rows = [q for q in questions if q["level"] == l and q["domain"] == domain]
            if rows:
                tasks.append(
                    dict(level=l, domain=domain, name=DOMAINS[domain], **tally(rows))
                )
        levels.append(
            dict(
                level=l,
                name=LEVELS[l],
                macro_pct=stat.mean(
                    r["rate_pct"]
                    for r in tasks
                    if r["level"] == l and r["domain"] != "T5"
                ),
                **tally(group),
            )
        )
        v = [x for x in vision if x["level"] == l]
        m = [x for x in v if x["prior"] and x["expected"] != x["prior"]]
        v7 = [x for x in grips if x["level"] == l and x["attempt"] == 1]
        v6 = [q for q in group if q["domain"] == "D6"]

        def tree(dom):
            return [
                p
                for p in trees
                if p["domain"] == dom and p["level"] == l and p["attempt"] == 1
            ]

        analysis[l] = dict(
            vision=len(v),
            misjudged=len(m),
            corrected=sum(x["corrected"] for x in m),
            misled=sum(
                x["prior"] == x["expected"] and x["submitted"] != x["expected"]
                for x in v
            ),
            look_ok=sum(x["actual_look"] == x["predicted_look"] for x in v),
            match_ok=sum(x["correct"] and x["pair_type"] == "常规" for x in v),
            conflict_ok=sum(x["correct"] and x["pair_type"] == "反差" for x in v),
            optimal=sum(p["first_optimal"] for p in tree("D5")),
            ambiguous=sum(cases[q["case"]]["ambiguous"] and q["k"] == 1 for q in v6),
            unique=sum(not cases[q["case"]]["ambiguous"] and q["k"] == 1 for q in v6),
            delivered=sum(x["delivered"] for x in v7),
            t_optimal=sum(p["first_optimal"] for p in tree("T5")),
            t_hit=sum(p["answer_correct"] for p in tree("T5")),
            t_unique=sum(p["unique"] for p in tree("T5")),
        )
    overview = dict(
        levels=levels,
        tasks=tasks,
        analysis=analysis,
        labels=DOMAINS,
        control=LEVELS,
        counts=Counter(k[:2] for k in cases),
        frozen=read(root / "manifest.json")["frozen"],
        preview=preview,
    )
    for key, dest in [("main", root), ("stress", root / "stress")]:
        if (dest / "audit.json").exists():
            overview[key] = read(dest / "audit.json")
    if attempts:
        start = min(datetime.fromisoformat(z["started"]) for z in attempts)
        end = max(
            datetime.fromisoformat(z["started"]) + timedelta(seconds=z["seconds"])
            for z in attempts
        )
        overview["wall_s"] = round((end - start).total_seconds(), 2)
    for name, rows in [
        ("levels", levels),
        ("tasks", tasks),
        ("questions", questions),
        ("attempts", attempts),
        ("steps", steps),
        ("vision", vision),
        ("grasp", grips),
        ("branches", trees),
    ]:
        csvout(root / (name + ".csv"), rows)
    write_json(root / "summary.json", overview)
    data = dict(
        **overview,
        questions=questions,
        attempts=attempts,
        traces=traces,
        vision_rows=vision,
        grips=grips,
    )
    (root / "results.js").write_text(
        "const DATA="
        + json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        + ";"
    )
    if (HERE / "dashboard.html").exists():
        shutil.copyfile(HERE / "dashboard.html", root / "index.html")
    print(
        "Closed units", len(questions), "sessions", len(attempts), "calls", len(steps)
    )
    for l in levels:
        print(l["level"], l["macro_pct"], l["rate_pct"], l["tokens"], l["seconds"])
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=DEFAULT)
    p.add_argument("--preview", action="store_true")
    a = p.parse_args()
    build(a.root, a.preview)
