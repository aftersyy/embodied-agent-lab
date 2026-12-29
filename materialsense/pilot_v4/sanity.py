"""Post hoc reference only. Never part of the model inputs or ranking."""

from materials_v4.match import policy

from .protocol import jobs, make
from .report import csvout


def main():
    rows = []
    for meta in jobs():
        if meta["task"] != "match" or meta["mode"] != "B":
            continue
        for kind in ("all", "x", "y", "adaptive"):
            env = make(meta)[1].env
            policy(env.opening(), env.step, kind)
            grade = env.assess()
            rows.append(
                {
                    "policy": kind,
                    "slot": meta["slot"],
                    "key": meta["key"],
                    **{
                        k: grade[k]
                        for k in (
                            "anon",
                            "answer",
                            "expected",
                            "hit",
                            "quality",
                            "queries",
                        )
                    },
                }
            )
    csvout("d10-reference.csv", rows)
    for kind in ("all", "x", "y", "adaptive"):
        group = [r for r in rows if r["policy"] == kind]
        assert len(group) == 36
        print(
            kind,
            len(group),
            sum(r["quality"] for r in group),
            sum(r["queries"] for r in group),
        )


if __name__ == "__main__":
    main()
