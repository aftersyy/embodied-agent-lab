"""Create a self-contained evidence review, without modifying or scoring the original run."""

import json

from process_review.replay import BASE, DEST, HERE, get, read, tab


def build():
    raw = read(DEST / "replay.json")
    assert len(raw["groups"]) == 8
    routes = {}
    summaries = []
    for ref, rs in raw["groups"].items():
        assert len(rs) == 24 and sum(r["original"] for r in rs) == 1
        original = next(r for r in rs if r["original"])
        valid = [r for r in rs if r["valid"]]
        best = min(valid, key=lambda r: (r["sim_s"], r["tip_xy_mm"]))
        routes[ref] = dict(
            original=original,
            best=best,
            n=len(valid),
            candidates=[
                {
                    k: s[k]
                    for k in [
                        "order",
                        "valid",
                        "tip_xy_mm",
                        "sim_s",
                        "peak_N",
                        "switches",
                    ]
                }
                for s in sorted(
                    rs, key=lambda r: (not r["valid"], r["sim_s"], r["tip_xy_mm"])
                )
            ],
        )
        summaries.append(
            dict(
                ref=ref,
                valid=len(valid),
                actual=original["order"],
                reference=best["order"],
                actual_s=original["sim_s"],
                reference_s=best["sim_s"],
                actual_mm=original["tip_xy_mm"],
                reference_mm=best["tip_xy_mm"],
                actual_peak_N=original["peak_N"],
                reference_peak_N=best["peak_N"],
                time_saved_pct=round((1 - best["sim_s"] / original["sim_s"]) * 100, 2),
                travel_saved_pct=round(
                    (1 - best["tip_xy_mm"] / original["tip_xy_mm"]) * 100, 2
                ),
            )
        )
    tab("summary.csv", summaries)
    book = read(BASE / "private.json")["D5-03"]["book"]
    assert book == {
        "S": [250, 10, "H"],
        "R": [250, 10, "S"],
        "H": [460, 10, "H"],
        "T": [460, 6, "H"],
    }
    assert [s["reply"].get("mode") for s in get("L2/D5-03/1")["steps"]] == [
        "weigh",
        "press",
        None,
    ]
    assert get("L3/D7-03/2")["steps"][2]["args"]["path"][0][4] == 1150

    def visible(ref):
        return [
            dict(
                basis=s["args"].get("basis", ""),
                intent=s["args"].get("intent", ""),
                parameters={
                    k: v for k, v in s["args"].items() if k not in ("basis", "intent")
                },
                observation=s["reply"],
            )
            for s in get(ref)["steps"]
        ]

    refs = [*routes, "L3/D7-04/1", "L3/D7-03/2", "L2/D5-03/1"]
    data = dict(
        routes=routes,
        landing=raw["landing"],
        book=book,
        public={r: visible(r) for r in refs},
    )
    html = (
        (HERE / "page.html")
        .read_text()
        .replace(
            "__PAYLOAD__",
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
                "</", "<\\/"
            ),
        )
    )
    (DEST / "index.html").write_text(html)
    print(
        "verified",
        len(summaries),
        "groups",
        sum(s["valid"] for s in summaries),
        "valid permutations",
    )


if __name__ == "__main__":
    build()
