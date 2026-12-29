"""Unscored sensitivity probe with two recorded preloads. No model calls."""

from itertools import product

from materials_v2.motion import Arm, act
from materials_v2.report import csvout
from materials_v2.run import DEFAULT, read


def main(root=DEFAULT):
    key = "D7-03"
    case = read(root / "private.json")[key]
    results = []
    for source, w, ms in product([1, 3], [20.8, 21.0, 21.2], [1000, 1200]):
        tr = read(root / f"L3/{key}/{source}/trace.json")
        a = Arm(case)
        # Keep approach and preloading timing. Change the final width and the time of upward motion.
        args = [s["args"] for s in tr["steps"][:3]]
        args[1]["path"][-1][4] = w
        args[2]["path"][0][4:] = [w, ms]
        for arg in args:
            act(a, "L3", arg)
        row = dict(
            case=key,
            approach_source=source,
            gap_mm=w,
            lift_ms=ms,
            peak_N=round(a.peak, 4),
            stop=a.halted is not None,
            height_mm=round(float(a.maxlift), 4),
        )
        print(row, flush=True)
        results.append(row)
    csvout(root / "sensitivity.csv", results)


if __name__ == "__main__":
    main()
