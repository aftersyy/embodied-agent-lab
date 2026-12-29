"""Matched-pair comparison, no requests or credentials required."""

import csv
import json
import math
import shutil
import zipfile
from collections import Counter
from pathlib import Path

import imageio_ffmpeg

from materials_v2.judge import assess
from materials_v2.motion import act, nums
from process_review.replay import BASE, read, reset
from process_score import score as rubric

from .client import EFFORT, MODEL
from .run import CASES, LEVELS, OUT, d

TITLES = {"kimi": "Kimi K3.1 Pro High", "astra": "GPT-6.3 Astra High"}
SOURCES = {"kimi": OUT / "raw", "astra": BASE}
NAMES = {"D3-01": "视触纠偏", "D2-03": "跨形态比对", "D7-03": "双指搬运"}
HERE = Path(__file__).resolve().parent


def verify(p, t):
    """Validate the provider, prompts, SDK, physical state and returned visual payloads."""
    level, name, _attempt = p.parts[-3:]
    rt = t["runtime"]
    assert (rt["level"], rt["case"], rt["model"], rt["provider"], rt["effort"]) == (
        level,
        name,
        MODEL,
        "moonshot",
        EFFORT,
    )
    assert rt["isolatedDynamicTools"] and rt["ephemeral"] and t["status"] == "done"
    prior = read(BASE / level / name / "1/trace.json")
    assert t["config"] == prior["config"]
    for k in ["codex", "rua", "mujoco"]:
        assert rt[k] == prior["runtime"][k]
    usage = rt["tokens"]
    assert (
        usage["totalTokens"]
        == sum(x["total"] for x in rt["requests"])
        == usage["inputTokens"] + usage["outputTokens"]
    )
    assert usage["totalTokens"] == rt["codexUsage"]["totalTokens"]
    assert all(
        m["model"] == MODEL and m["effort"] == EFFORT and m["images"] >= 1
        for m in rt["requests"]
    )
    cfg = t["config"]
    sdk = read(next(p.glob("uni/*/result.json")))
    assert sdk["accepted"] and sdk["task_success"] == t["grade"]["correct"]
    wire = [json.loads(line) for line in (p / "wire.jsonl").read_text().splitlines()]
    assert [z["type"] for z in wire] == ["thread/start", "turn/start"] + [
        "call",
        "reply",
    ] * len(t["steps"]) + ["final"]
    setup = wire[0]["data"]
    turn = wire[1]["data"]
    assert (
        setup["modelProvider"] == "moonshot"
        and setup["model"] == turn["model"] == MODEL
    )
    assert (
        setup["ephemeral"]
        and setup["isolatedDynamicTools"]
        and not setup["allowProviderModelFallback"]
    )
    assert (
        setup["dynamicTools"] == cfg["tools"]
        and setup["sandbox"] == "read-only"
        and not setup["environments"]
    )
    assert turn["effort"] == EFFORT and turn["input"][0]["text"] == cfg["prompt"]
    assert turn["input"][1]["url"] == d.image_url(p / "board.jpg")
    assert cfg["board_digest"] == d.digest(p / "board.jpg")
    c, sim = reset(name)
    assert assess(c, t["steps"]) == t["grade"]
    result = Counter(
        attempts=1,
        calls=len(t["steps"]),
        tokens=usage["totalTokens"],
        requests=len(rt["requests"]),
    )
    left = c["budget"]
    for i, s in enumerate(t["steps"]):
        req = wire[2 + i * 2]["data"]["params"]
        args = req["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        assert (
            req["tool"] == s["tool"]
            and req["callId"] == s["id"]
            and req["threadId"] == turn["threadId"]
            and args == s["args"]
        )
        replies = wire[3 + i * 2]["data"]["result"]["contentItems"]
        assert json.loads(replies[0]["text"]) == s["reply"]
        assert len(replies) == 1 + int("jpg" in s)
        assert s["before"] == left
        left -= s["cost"]
        if "jpg" not in s:
            continue
        result["actions"] += 1
        assert replies[1]["imageUrl"] == d.image_url(p / s["jpg"]) and s[
            "image_digest"
        ] == d.digest(p / s["jpg"])
        with (p / s["csv"]).open() as f:
            data = csv.reader(f)
            header = next(data)
            n = 0
            points = []

            def emit(row, source=data, h=header, record=points):
                nonlocal n
                state = {
                    **row,
                    **dict(
                        zip(
                            ("cmd_x", "cmd_y", "cmd_z", "yaw", "hand"),
                            sim.pose,
                            strict=True,
                        )
                    ),
                    **{f"q{i}": q for i, q in enumerate(sim.d.qpos[:31])},
                }
                assert list(state) == h
                assert next(source) == [
                    v if isinstance(v, str) else str(round(float(v), 7))
                    for v in state.values()
                ]
                if n % 4 == 0:
                    record.append(
                        nums(
                            [
                                row["t"],
                                row["F"],
                                row["F2"],
                                row.get("obj_z", row.get("sink")),
                            ]
                        )
                    )
                n += 1

            sim.emit = emit
            obs = act(
                sim,
                level,
                {k: v for k, v in args.items() if k not in ("basis", "intent")},
            )
            assert dict(obs, remaining=left) == s["reply"]
            assert next(data, None) is None and points == s["series"]
        frames, _ = imageio_ffmpeg.count_frames_and_secs(str(p / s["video"]))
        assert frames == (n + 19) // 20
        result.update(sensor_rows=n, frames=frames)
    return result


def traces(root, level, key):
    for i in range(1, 4):
        p = root / level / key / str(i)
        path = p / "trace.json"
        if not path.is_file():
            break
        t = read(path)
        if t["status"] != "done":
            break
        yield p, t
        if t["grade"]["correct"]:
            break


def collect(
    cases=CASES,
    validate=True,
    *,
    sources=SOURCES,
    titles=TITLES,
    names=NAMES,
    score_attempt=rubric.episode,
):
    bank = read(BASE / "private.json")
    totals = Counter()
    samples = []
    eps = {}
    for case in cases:
        if not all(
            (z := list(traces(root, l, case)))
            and (z[-1][1]["grade"]["correct"] or len(z) == 3)
            for root in sources.values()
            for l in LEVELS
        ):
            raise RuntimeError("未完成 " + case)
        for family, root in sources.items():
            for level in LEVELS:
                es = []
                for p, t in traces(root, level, case):
                    ref = str(p.relative_to(root))
                    if validate:
                        if family == "kimi":
                            totals.update(verify(p, t))
                        else:
                            rubric.verify(ref, bank[case], t)
                    e = score_attempt(ref, bank[case], t)
                    e.update(
                        family=family,
                        ref=family + "/" + ref,
                        requests=t["runtime"].get("requests", []),
                    )
                    eps[e["ref"]] = e
                    es.append(e)
                assert es and (len(es) == 3 or es[-1]["ok"])
                u = dict(
                    level=level,
                    key=case,
                    domain=case[:2],
                    family=family,
                    ok=es[-1]["ok"],
                    refs=[e["ref"] for e in es],
                    first=es[0]["ok"],
                    rate=100 * es[-1]["ok"] / len(es),
                    calls=sum(len(e["steps"]) for e in es),
                    moves=sum("jpg" in s for e in es for s in e["steps"]),
                    cost=[],
                    **{
                        k: sum(e[k] for e in es)
                        for k in (
                            "tokens",
                            "seconds",
                            "input",
                            "output",
                            "cached",
                            "unsafe",
                            "invalid",
                        )
                    },
                )
                samples.append(u)
    # Compare all settings with one common token/time denominator per item.
    for u in samples:
        for field, code in [("tokens", "E1"), ("seconds", "E2")]:
            best = min(
                (v for v in samples if v["key"] == u["key"] and v["ok"]),
                key=lambda v, field=field: v[field],
            )
            cost = 100 * best[field] / u[field] if u["ok"] else 0
            fmt = (
                (lambda n: f"{n:,} tokens")
                if field == "tokens"
                else (lambda n: f"{n:.3f} 秒")
            )
            u["cost"].append(
                rubric.mark(
                    code,
                    cost,
                    f"累计 {fmt(u[field])}，同题最低 {fmt(best[field])}（{titles[best['family']]} · {best['level']}）。"
                    + ("" if u["ok"] else "未通过，计零。"),
                )
            )
        rubric.local_parts(u["cost"])
        q = rubric.rollup([u], eps)
        u.update({k: q[k] for k in ["axes", "process", "total", "decision"]})
        assert math.isclose(q["axes"]["R"], u["rate"])
    scores = {}
    for family in sources:
        scores[family] = {}
        for level in LEVELS:
            items = [
                u for u in samples if u["family"] == family and u["level"] == level
            ]
            g = rubric.rollup(items, eps, True)
            g["noLook"] = rubric.rollup(items, eps, omit=["S1"])["total"]
            g["noCost"] = sum(
                rubric.AXES[k][1] * v for k, v in g["axes"].items() if k != "E"
            ) / sum(rubric.AXES[k][1] for k in g["axes"] if k != "E")
            g["noReadback"] = rubric.rollup(items, eps, omit=["S3"])["total"]
            scores[family][level] = g
            for u in items:
                for ref in u["refs"]:
                    for s in eps[ref]["steps"]:
                        s["loss"] = sum(m["loss"] for m in s["marks"])
                        s["processLoss"] = sum(m["processLoss"] for m in s["marks"])
            assert math.isclose(
                g["total"],
                100
                - sum(m["loss"] for u in items for m in u["cost"])
                - sum(
                    s["loss"]
                    for u in items
                    for ref in u["refs"]
                    for s in eps[ref]["steps"]
                ),
            )
    return {
        "families": titles,
        "cases": list(cases),
        "names": names,
        "axes": rubric.AXES,
        "levels": rubric.LEVELS,
        "rules": rubric.RULES,
        "units": samples,
        "eps": eps,
        "score": scores,
        "checks": dict(totals),
    }


def write_table(file, header, rows, folder=OUT):
    with (folder / file).open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            assert len(row) == len(header)
            writer.writerow([round(v, 8) if isinstance(v, float) else v for v in row])


def save(data, folder=OUT, *, sources=SOURCES, template=HERE / "compare.html"):
    folder.mkdir(exist_ok=True, parents=True)
    levels = []
    samples = []
    steps = []
    items = []
    req = []
    axes = data["axes"]
    for name, display in data["families"].items():
        for l, g in data["score"][name].items():
            levels.append(
                [
                    display,
                    l,
                    g["first"],
                    g["ok"],
                    g["n"],
                    g["rate"],
                    g["attempts"],
                    g["process"],
                    g["total"],
                    g["decision"],
                    *[g["axes"].get(k) for k in axes],
                    g["noLook"],
                    g["noCost"],
                    g["tokens"],
                    g["input"],
                    g["cached"],
                    g["output"],
                    g["seconds"],
                    g["calls"],
                    g["moves"],
                    g["unsafe"],
                    g["invalid"],
                ]
            )
    for u in data["units"]:
        prefix = [data["families"][u["family"]], u["level"], u["key"]]
        samples.append(
            [
                *prefix,
                u["first"],
                u["ok"],
                len(u["refs"]),
                u["rate"],
                u["process"],
                u["total"],
                u["decision"],
                *[u["axes"].get(k) for k in axes],
                u["tokens"],
                u["input"],
                u["cached"],
                u["output"],
                u["seconds"],
                u["calls"],
                u["moves"],
                u["unsafe"],
                u["invalid"],
            ]
        )

        def marks(ms, pref):
            for m in ms:
                items.append(
                    [
                        *pref,
                        m["code"],
                        rubric.RULES[m["code"]][0],
                        m["score"],
                        m["localLoss"],
                        m["processLoss"],
                        m["loss"],
                        m["why"],
                    ]
                )

        marks(u["cost"], [*prefix, "", "题目结算"])
        for ref in u["refs"]:
            e = data["eps"][ref]
            source = sources[u["family"]] / ref.split("/", 1)[1]
            f = folder / "media" / ref
            f.mkdir(exist_ok=True, parents=True)
            for n in ["board.jpg"] + [
                s[k] for s in e["steps"] for k in ["jpg", "csv", "video"] if k in s
            ]:
                if not (f / n).is_file() or d.digest(f / n) != d.digest(source / n):
                    shutil.copyfile(source / n, f / n)
            for j, z in enumerate(e["requests"], 1):
                req.append(
                    [
                        *prefix,
                        e["attempt"],
                        j,
                        z["model"],
                        z["effort"],
                        z["images"],
                        z["total"],
                        z["input"],
                        z["cached"],
                        z["output"],
                        z["seconds"],
                    ]
                )
            for s in e["steps"]:
                pref = [*prefix, e["attempt"], s["i"]]
                marks(s["marks"], pref)
                steps.append(
                    [
                        *pref,
                        s["title"],
                        s["tool"],
                        s["reply"]["status"],
                        s["score"],
                        100 - s["score"],
                        s["processLoss"],
                        s["loss"],
                        " ｜ ".join(
                            f"{m['code']} 扣 {m['localLoss']:.2f} · {m['why']}"
                            for m in s["marks"]
                            if m["localLoss"] > 1e-9
                        )
                        or "无",
                        s["args"].get("basis"),
                        s["args"].get("intent"),
                        json.dumps(
                            {
                                k: v
                                for k, v in s["args"].items()
                                if k not in ("basis", "intent")
                            },
                            ensure_ascii=False,
                        ),
                        json.dumps(s["reply"], ensure_ascii=False),
                        s["t"],
                        s["end"],
                        "index.html#" + ref + "/" + str(s["i"]),
                    ]
                )
    tail = [
        "累计 Token",
        "输入",
        "其中缓存",
        "输出",
        "累计秒",
        "工具调用",
        "物理动作",
        "停机次数",
        "无效请求",
    ]
    axistitles = [v[0] for v in axes.values()]
    prefix = ["模型", "层级", "题号"]
    write_table(
        "levels.csv",
        [
            "模型",
            "层级",
            "首过题数",
            "完成题数",
            "题量",
            "1/k (%)",
            "尝试次数",
            "过程分",
            "综合分",
            "决策分",
            *axistitles,
            "去外观综合分",
            "去资源综合分",
            *tail,
        ],
        levels,
        folder,
    )
    write_table(
        "cases.csv",
        [
            *prefix,
            "首过",
            "最终通过",
            "尝试次数",
            "1/k (%)",
            "过程分",
            "综合分",
            "决策分",
            *axistitles,
            *tail,
        ],
        samples,
        folder,
    )
    write_table(
        "steps.csv",
        [
            *prefix,
            "尝试",
            "步骤",
            "动作",
            "工具",
            "回执",
            "单步分",
            "扣分",
            "影响过程分",
            "影响综合分",
            "扣分说明",
            "公开依据",
            "操作目的",
            "参数",
            "反馈",
            "调用开始秒",
            "调用结束秒",
            "步骤链接",
        ],
        steps,
        folder,
    )
    write_table(
        "ledger.csv",
        [
            *prefix,
            "尝试",
            "步骤",
            "指标",
            "名称",
            "得分",
            "本步或本次结算扣分",
            "影响层过程分",
            "影响层综合分",
            "证据",
        ],
        items,
        folder,
    )
    write_table(
        "requests.csv",
        [
            *prefix,
            "尝试",
            "请求序号",
            "返回模型",
            "请求强度",
            "累计上下文图像数",
            "Token",
            "输入",
            "其中缓存",
            "输出",
            "接口耗时秒",
        ],
        req,
        folder,
    )
    payload = json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    (folder / "comparison.json").write_text(payload)
    (folder / "audit.json").write_text(json.dumps(data["checks"], indent=2))
    tmp = folder / ".report.tmp"
    tmp.write_text(
        template.read_text().replace("/*DATA*/", payload.replace("<", r"\u003c"))
    )
    tmp.replace(folder / "index.html")


def pack():
    with zipfile.ZipFile(
        OUT.parent / "kimi-pilot.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=5
    ) as z:
        for name in [
            "index.html",
            "comparison.json",
            "audit.json",
            "levels.csv",
            "cases.csv",
            "steps.csv",
            "ledger.csv",
            "requests.csv",
            "report.md",
            "radar.png",
        ]:
            if (OUT / name).is_file():
                z.write(OUT / name, Path("MaterialSense-Kimi") / name)
        for x in (OUT / "media").rglob("*"):
            if x.is_file() and x.suffix in {".jpg", ".mp4", ".csv"}:
                z.write(x, Path("MaterialSense-Kimi") / x.relative_to(OUT))
    with zipfile.ZipFile(OUT.parent / "kimi-pilot.zip") as z:
        assert z.testzip() is None


def report():
    data = collect()
    save(data)
    print("对照校验完成", data["checks"])
    return data


if __name__ == "__main__":
    report()
