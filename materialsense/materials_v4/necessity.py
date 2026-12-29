"""RQ1. Exhaustive finite-card information audit; no rollout, network or model calls."""

import csv
import itertools
import json
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from materials_v3.bank import LABELS, LEVELS, OUT, PROBES, digest, make
from materials_v3.core import Episode, filters

SOURCE = OUT / "probe/traces.jsonl"
DEST = OUT.parent / "v4/necessity"
SPLITS = ("dev", "transfer")
ARMS = ("V", "VM", "VT", "VMT")
DOMAINS = ("D1", "D2", "D3", "D4", "D5", "D6", "D8")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def depth(pair, force):
    h, k = pair
    return min(force, h + (force - h) / (1 + k))


def visible(row, channels):
    """Map a public row to the largest ideal observable signature."""
    return {
        k: round(depth(v, 1.45), 8) if isinstance(v, list) else v
        for k, v in row["attributes"].items()
        if k[-1] in channels
    }


def partition(rows, channels):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[json.dumps(visible(row, channels), sort_keys=True)].append(i)
    return list(groups.values())


def score(rows, indices):
    votes = Counter(rows[i]["answer"] for i in indices)
    return max(votes.values()), len(indices) if len(votes) == 1 else 0


def ceiling(rows, channels):
    groups = partition(rows, channels)
    return tuple(map(sum, zip(*(score(rows, g) for g in groups))))


def budgeted(rows, channels, budget):
    """Independent optima for MAP accuracy and unambiguous coverage in an ideal query tree."""
    keys = sorted(visible(rows[0], channels))

    @lru_cache(None)
    def best(indices, left):
        ans = score(rows, indices)
        if left and not ans[1]:
            for key in keys:
                buckets = defaultdict(list)
                for i in indices:
                    buckets[json.dumps(visible(rows[i], channels)[key])].append(i)
                if len(buckets) > 1:
                    values = [best(tuple(g), left - 1) for g in buckets.values()]
                    ans = tuple(max(a, sum(b)) for a, b in zip(ans, zip(*values)))
        return ans

    return best(tuple(range(len(rows))), budget)


def curve_check(rows, split):
    """D4 only. Separate ideal curves using controlled force, without exposing h or K."""

    pairs = list(itertools.combinations([r["attributes"]["AC"] for r in rows], 2))
    gaps = {
        str(f): [abs(depth(a, f) - depth(b, f)) for a, b in pairs] for f in (1.45, 2.4)
    }
    # Intervals of radius .018 about two predictions must be disjoint.
    require(
        min(gaps["1.45"]) > 0.036, "D4 ideal single query no longer identifies all rows"
    )
    return {
        "split": split,
        "min_gap_mm": {f: round(min(g), 6) for f, g in gaps.items()},
        "overlaps": {f: sum(v <= 0.036 for v in g) for f, g in gaps.items()},
    }


def public_trace(t):
    return digest(
        [
            [e["tool"], e["args"], e["reply"]]
            for e in t["events"]
            if e["tool"] != "submit"
        ]
    )


def load(source):
    traces = {}
    for line in source.read_text().splitlines():
        row = json.loads(line)
        if row["policy"] != "adaptive" or row["arm"] not in ARMS:
            continue
        k = tuple(row[a] for a in ("split", "level", "key", "arm"))
        require(k not in traces, f"duplicate {k}")
        ev = row["events"]
        statuses = {e["reply"]["status"] for e in ev}
        require(
            ev[0]["tool"] == "prior"
            and ev[-1]["tool"] == "submit"
            and ev[-1]["reply"]["status"] == "sealed"
            and ev[-1]["args"]["answer"] == row["answer"],
            f"unsealed or inconsistent {k}",
        )
        require(
            row["safe"] == int("safety_stop" not in statuses)
            and row["legal"]
            == int(not statuses.intersection({"invalid", "locked", "over_budget"})),
            f"incorrect compliance flags {k}",
        )
        require(
            row["strict"]
            == int(row["answer"] == row["expected"] and row["legal"] and row["safe"]),
            f"strict {k}",
        )
        require(row["certified"] == row["strict"] * row["evidence"], f"certified {k}")
        row["prefix"] = public_trace(row)
        traces[k] = row
    return traces


def compatible(rows, trace):
    # Public-only replay, deliberately ignoring internal trace hashes or forces.
    left = rows
    for e in trace["events"]:
        o = e["reply"]
        if o["status"] == "masked":
            require(
                set(o) <= {"status", "site", "mode", "remaining", "command"},
                "masked channel disclosed fields",
            )
        if o["status"] == "measured":
            channel = {"press": "C", "scan": "T", "weigh": "M"}[o["mode"]]
            require(channel in PROBES[trace["arm"]], "measurement in hidden channel")
        left = filters(left, o)
        require(left and len(left) == e["left_n"], "inconsistent public evidence")
    require(
        trace["evidence"] == int({r["answer"] for r in left} == {trace["expected"]}),
        "incorrect evidence flag",
    )
    return {
        i for i, r in enumerate(rows) if r in left and r["answer"] == trace["expected"]
    }


def match(candidates):
    # Existence check only. Some answer-equivalent rows may be interchangeable.
    owners = {}

    def visit(k, seen):
        for i in sorted(candidates[k]):
            if i in seen:
                continue
            seen.add(i)
            if i not in owners or visit(owners[i], seen):
                owners[i] = k
                return True
        return False

    require(
        all(visit(k, set()) for k in candidates),
        "no balanced assignment fits the public observations",
    )
    return owners


def audit(source=SOURCE):
    traces = load(source)
    classes, cells, curves, examples, details = [], [], [], [], []
    profiles = []
    checked = 0
    for split in SPLITS:
        bank = make(split)
        blocks = defaultdict(list)
        for key, case in bank.items():
            blocks[case["block"]].append(key)
        for block, keys in blocks.items():
            card = bank[keys[0]]["card"]
            domain, rows = card["domain"], card["rows"]
            require(domain in DOMAINS and len(rows) == len(keys), block)
            require(all(bank[k]["card"] == card for k in keys), "mixed opening card")
            if domain == "D4":
                curves.append(curve_check(rows, split))
            info = {"split": split, "domain": domain, "block": block}
            ideal = {}
            for arm in ARMS:
                channels = PROBES[arm]
                ideal[arm] = ceiling(rows, channels)
                require(
                    ideal[arm] == budgeted(rows, channels, card["budget"]),
                    f"budget gap {block} {arm}",
                )
                for group in partition(rows, channels):
                    corr, unique = score(rows, group)
                    classes.append(
                        {
                            **info,
                            "arm": arm,
                            "observed": visible(rows[group[0]], channels),
                            "rows": [i + 1 for i in group],
                            "answer_counts": dict(
                                Counter(rows[i]["answer"] for i in group)
                            ),
                            "n": len(group),
                            "map_n": corr,
                            "unique_n": unique,
                        }
                    )
            require(ideal["VMT"] == (len(rows), len(rows)), "full channel ambiguous")
            for i, row in enumerate(rows):
                item = {**info, "row_no": i + 1, "answer": row["answer"]}
                for key, available in (
                    ("t3", "M"),
                    ("mass", "CT"),
                    ("press", "MT"),
                    ("pitch", "MC"),
                ):
                    twins = [
                        j + 1
                        for j, other in enumerate(rows)
                        if visible(row, available) == visible(other, available)
                        and row["answer"] != other["answer"]
                    ]
                    item[key] = int(bool(twins))
                    item[key + "_other_rows"] = twins
                profiles.append(item)
            mapped = match(
                {
                    k: set.intersection(
                        *(
                            compatible(rows, traces[split, l, k, a])
                            for l in LEVELS
                            for a in ARMS
                        )
                    )
                    for k in keys
                }
            )
            for level in LEVELS:
                joint = {
                    arm: [traces[split, level, k, arm] for k in keys] for arm in ARMS
                }
                # Recompute the full opening digest incl. rendered board bytes, names, budgets and schemas.
                protocol = digest(Episode(bank[keys[0]], level, "VMT", split).opening())
                for arm, cohort in joint.items():
                    for g in partition(rows, PROBES[arm]):
                        prefixes = {
                            traces[split, level, mapped[i], arm]["prefix"] for i in g
                        }
                        require(
                            len(prefixes) == 1,
                            f"same profile different public history {info} {level} {arm}",
                        )
                    require(
                        all(
                            t["protocol"] == protocol
                            and t["domain"] == domain
                            and t["block"] == block
                            for t in cohort
                        ),
                        f"opening mismatch {info}",
                    )
                    require(
                        Counter(t["expected"] for t in cohort)
                        == Counter(r["answer"] for r in rows),
                        "unbalanced public table",
                    )
                    wins = losses = 0
                    for full, t in zip(joint["VMT"], cohort):
                        checked += 1
                        require(
                            t["expected"] == full["expected"]
                            and t["events"][0]["args"] == full["events"][0]["args"],
                            "not paired",
                        )
                        delta = full["strict"] - t["strict"]
                        wins += delta > 0
                        losses += delta < 0
                        details.append(
                            {
                                **info,
                                "level": level,
                                "arm": arm,
                                "key": t["key"],
                                "protocol": protocol,
                                "expected": t["expected"],
                                "answer": t["answer"],
                                "strict": t["strict"],
                                "certified": t["certified"],
                                "full_answer": full["answer"],
                                "full_strict": full["strict"],
                                "delta": delta,
                            }
                        )
                    witnesses = []
                    for a, b in itertools.combinations(cohort, 2):
                        if (
                            a["expected"] != b["expected"]
                            and a["prefix"] == b["prefix"]
                        ):
                            require(
                                a["answer"] == b["answer"],
                                "same public trace led to different deterministic answers",
                            )
                            witnesses.append((a, b))
                    if witnesses:
                        a, b = witnesses[0]
                        examples.append(
                            {
                                **info,
                                "level": level,
                                "arm": arm,
                                "protocol": protocol,
                                "prefix": a["prefix"],
                                "a": a["key"],
                                "b": b["key"],
                                "a_truth": a["expected"],
                                "b_truth": b["expected"],
                                "answer": a["answer"],
                                "witness_pairs": len(witnesses),
                            }
                        )
                    resolved = 0
                    for a, b in witnesses:
                        left, right = (
                            traces[split, level, k["key"], "VMT"] for k in (a, b)
                        )
                        resolved += bool(
                            left["prefix"] != right["prefix"]
                            and left["certified"]
                            and right["certified"]
                        )
                    upper, cover = ideal[arm]
                    values = {
                        name: sum(t[name] for t in cohort)
                        for name in ("strict", "certified", "evidence")
                    }
                    require(
                        values["strict"] <= upper and values["evidence"] <= cover,
                        f"ceiling violation: {info},{arm},{level}",
                    )
                    cells.append(
                        {
                            **info,
                            "level": level,
                            "arm": arm,
                            "n": len(rows),
                            "upper": upper,
                            "coverage": cover,
                            "witness_pairs": len(witnesses),
                            "pairs_resolved": resolved,
                            "win": wins,
                            "loss": losses,
                            "tie": len(rows) - wins - losses,
                            **values,
                        }
                    )
    require(checked == len(traces), "unexpected traces")

    def summarize(domain, split=None, level=None):
        group = [
            r
            for r in cells
            if (r["domain"] == domain or domain == "ALL")
            and (not split or r["split"] == split)
            and (not level or r["level"] == level)
        ]
        arms = {}
        for arm in ARMS:
            rs = [r for r in group if r["arm"] == arm]
            n = sum(r["n"] for r in rs)
            counts = {
                k: sum(r[k] for r in rs)
                for k in (
                    "upper",
                    "coverage",
                    "strict",
                    "certified",
                    "evidence",
                    "win",
                    "loss",
                    "tie",
                )
            }
            arms[arm] = {
                key: (val / n if key not in ("win", "loss", "tie") else val)
                for key, val in counts.items()
            }
        copies = 1 if level else len(LEVELS)
        n //= copies
        selected = [
            p
            for p in profiles
            if (domain == "ALL" or p["domain"] == domain)
            and (not split or p["split"] == split)
        ]
        needed = {k: sum(p[k] for p in selected) for k in ("mass", "press", "pitch")}
        t3_n = sum(p["t3"] for p in selected)
        require(
            len(selected) == n
            and t3_n == round(n * (arms["VMT"]["coverage"] - arms["VM"]["coverage"])),
            "inconsistent T3 counts",
        )
        status = (
            "称重已充分"
            if t3_n == 0
            else "条件 T3 · 全部"
            if t3_n == n
            else "条件 T3 · 部分"
        )
        return {
            "domain": domain,
            "label": LABELS.get(domain, "按配置合计"),
            "split": split or "all",
            "level": level or "all",
            "n": n,
            "paired_n": n * copies,
            "t3_n": t3_n,
            "attribute_need": needed,
            "vm_twins": {
                field: sum(r[field] for r in group if r["arm"] == "VM")
                for field in ("witness_pairs", "pairs_resolved")
            },
            "status": status,
            "arms": arms,
        }

    labels = (*DOMAINS, "ALL")
    summary = {
        "source_sha256": digest(source.read_bytes()),
        "policy": "adaptive",
        "episodes": checked,
        "domains": [summarize(d) for d in labels],
        "groups": [summarize(d, s, l) for s in SPLITS for l in LEVELS for d in labels],
        "d4": curves,
        "same_opening_checks": len(cells) // len(ARMS),
        "scope": "均匀公开物理配置、理想属性可见、无其他侧信道。T3 为确定正确所需的信息条件，T1/T2/T4 待证。",
    }
    return summary, {
        "profiles": profiles,
        "classes": classes,
        "blocks": cells,
        "witnesses": examples,
        "matched": details,
    }


def main():
    summary, tables = audit()
    DEST.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with (DEST / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as fp:
            writer = csv.DictWriter(fp, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        k: json.dumps(v, ensure_ascii=False)
                        if isinstance(v, (list, dict))
                        else v
                        for k, v in row.items()
                    }
                )
    (DEST / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    (DEST / "README.md").write_text(Path(__file__).with_suffix(".md").read_text())
    for r in summary["domains"]:
        print(
            r["domain"],
            r["n"],
            r["t3_n"],
            {
                a: [
                    round(t[k] * 100, 2)
                    for k in ("upper", "coverage", "strict", "certified")
                ]
                for a, t in r["arms"].items()
            },
        )


if __name__ == "__main__":
    main()
