"""Static viewer, including both public receipts and post-episode attribution."""

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from .analysis import read, score_steps
from .bank import LABELS, LEVELS, OUT, brief, digest, make
from .probe import table

HERE = Path(__file__).resolve().parent


def load(rel):
    return json.loads((OUT / rel).read_text())


def metrics(records):
    # Rates are fractions. Aggregate within a domain, then give each domain one vote.
    buckets = defaultdict(list)
    for r in records:
        if r["policy"] == "adaptive":
            buckets[r["split"], r["level"], r["arm"], r["domain"]].append(r)
    rows = []
    for (split, l, arm, d), rs in buckets.items():
        answers = sorted({r["expected"] for r in rs})

        def recall(a, rs=rs):
            return mean(r["exact"] for r in rs if r["expected"] == a)

        first_bad = [r for r in rs if not r["prior_correct"]]
        first_ok = [r for r in rs if r["prior_correct"]]
        extra = [
            r["extra_after_proof"] for r in rs if r["extra_after_proof"] is not None
        ]
        rows.append(
            {
                "split": split,
                "level": l,
                "arm": arm,
                "domain": d,
                "n": len(rs),
                "strict": mean(r["strict"] for r in rs),
                "balanced_recall": mean(recall(a) for a in answers),
                "certified": mean(r["certified"] for r in rs),
                "touches": mean(r["touches"] for r in rs),
                "brier": mean(r["brier"] for r in rs if r["brier"] is not None),
                "prior_wrong": len(first_bad),
                "fixed": sum(r["semantic"] for r in first_bad),
                "prior_correct": len(first_ok),
                "spoiled": sum(not r["semantic"] for r in first_ok),
                "n_proof": len(extra),
                "after_proof": mean(extra) if extra else None,
            }
        )
    table(OUT / "probe/diagnostics.csv", rows)
    cells = defaultdict(dict)
    for r in rows:
        cells[r["split"], r["level"], r["domain"]][r["arm"]] = r
    effects = []
    for (split, level, domain), cell in sorted(cells.items()):
        v, m, t, mt = (cell[a]["strict"] for a in ("V", "VM", "VT", "VMT"))
        effects.append(
            {
                "split": split,
                "level": level,
                "domain": domain,
                "n": cell["V"]["n"],
                "VT-V pp": round(100 * (t - v), 3),
                "VM-V pp": round(100 * (m - v), 3),
                "VMT-VM pp": round(100 * (mt - m), 3),
                "VMT-VT pp": round(100 * (mt - t), 3),
                "interaction pp": round(100 * (mt - m - t + v), 3),
            }
        )
    table(OUT / "probe/factorial.csv", effects)
    aggs = []
    for s, l, a in sorted({(r["split"], r["level"], r["arm"]) for r in rows}):
        b = [r for r in rows if (r["split"], r["level"], r["arm"]) == (s, l, a)]
        assert len(b) == 7
        aggs.append(
            dict(
                split=s,
                level=l,
                arm=a,
                n=sum(r["n"] for r in b),
                **{
                    k: round(mean(v[k] for v in b), 6)
                    for k in (
                        "strict",
                        "certified",
                        "balanced_recall",
                        "touches",
                        "brier",
                    )
                },
            )
        )
    table(OUT / "probe/macro.csv", aggs)
    return aggs


def build():
    raw = read()
    aggs = metrics(raw)
    retro = load("retro/summary.json")
    docs = json.loads((HERE / "sources.json").read_text())
    audit = load("boards/audit.json")
    assert len(audit) == 104
    seen = {}
    pub = {}
    for r in audit:
        k = r["split"], r["block"]
        h = [r[key] for key in ("image", "public", "instructions")]
        assert h == seen.setdefault(k, h)
        assert digest((OUT / "boards" / k[0] / (k[1] + ".jpg")).read_bytes()) == h[0]
    assert len(seen) == 20
    cases = {s: make(s) for s in ("dev", "transfer")}
    cards = {}
    for s, b in cases.items():
        for c in b.values():
            assert digest(c["card"]) == seen[s, c["block"]][1]
            assert [digest(brief(c["card"], l)) for l in LEVELS] == seen[s, c["block"]][
                2
            ]
            cards[s + "/" + c["block"]] = c["card"]
    with (OUT / "plan/full.csv").open(encoding="utf-8-sig") as stream:
        schedule = {
            (v["split"], v["level"], v["key"], v["arm"]): v["protocol_sha256"]
            for v in csv.DictReader(stream)
            if not v["fault"]
        }
    assert len(schedule) == 1872
    assert len(raw) == 2128 and sum(r["calls"] for r in raw) == 10090
    clean = []
    for r in raw:
        assert schedule[r["split"], r["level"], r["key"], r["arm"]] == r["protocol"]
        decisions = score_steps(r, cases[r["split"]][r["key"]]["card"])
        k = r["split"], r["level"], r["block"], r["arm"] in ("DROP", "REC")
        assert r["protocol"] == pub.setdefault(k, r["protocol"])
        ex = []
        for s, t in zip(r["events"], decisions, strict=True):
            ex.append(
                [
                    s["tool"],
                    s["args"],
                    s["reply"],
                    s["prior_n"],
                    s["left_n"],
                    round(t["gain_bits"], 3),
                    t["loss_pp"] if t["opportunity_score"] is not None else None,
                    t["extra_expected"],
                    t["reason"],
                    s["charge"],
                ]
            )
        clean.append(
            dict(
                **{
                    k: r[k]
                    for k in [
                        "split",
                        "level",
                        "domain",
                        "key",
                        "block",
                        "arm",
                        "policy",
                        "strict",
                        "certified",
                        "touches",
                        "answer",
                        "expected",
                        "correct_curve",
                        "brier",
                    ]
                },
                events=ex,
            )
        )
    assert len(pub) == 120
    with (OUT / "retro/steps.csv").open(encoding="utf-8-sig") as f:
        v2 = defaultdict(list)
        for r in csv.DictReader(f):
            v2[r["ref"]].append(
                [
                    r[k]
                    for k in (
                        "step",
                        "action",
                        "status",
                        "v2_score",
                        "v2_loss",
                        "v2_reasons",
                        "diagnosis",
                    )
                ]
            )
    assert len(v2) == 389
    out = {
        "labels": LABELS,
        "history": retro,
        "oldsteps": v2,
        "refs": docs,
        "carry": load("carry/summary.json"),
        "motion": load("carry/episodes.json"),
        "records": clean,
        "macro": aggs,
        "cards": cards,
    }
    html = (HERE / "view.html").read_text()
    payload = json.dumps(
        out, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", r"\u003c")
    assert html.count("/*DATA*/") == 1
    (OUT / "index.html").write_text(html.replace("/*DATA*/", payload))
    print(
        "Protocol groups",
        len(pub),
        "episodes",
        len(raw),
        "history",
        len(v2),
        "bytes",
        (OUT / "index.html").stat().st_size,
    )


if __name__ == "__main__":
    build()
