"""Rebuild the published numbers offline using only Python 3.10+."""
import argparse
import csv
import hashlib
import json
import math
import zipfile
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "materialsense/data"
V = ROOT / "video/data"
OUT = ROOT / "docs/data/metrics.js"
MODELS = ["GPT", "Kimi", "DeepSeek", "Qwen"]
CONTROLS = {"单次偏移", "屏蔽读数", "缺失签样"}


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def grouped(records, key):
    groups = defaultdict(list)
    for row in records:
        groups[row[key]].append(row)
    return groups


def passed(records, column="首次通过数"):
    return sum(int(r[column]) for r in records)


class MeasurementButtons(HTMLParser):
    """Collect the replay links shown on the experiment design page."""

    def __init__(self):
        super().__init__()
        self.examples = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "button" and "data-record" in fields:
            self.examples.append(fields)


def verify_examples(cases, observations):
    page = MeasurementButtons()
    page.feed((ROOT / "docs/rua/index.html").read_text(encoding="utf-8"))
    targets = {"G04": ("press", ("hold_N", "depth_mm")),
               "G05": ("weigh", ("mass_g",)),
               "G11": ("scan", ("interval_mm",))}
    assert [b["data-key"] for b in page.examples] == list(targets)
    pictures = set()
    for button in page.examples:
        key = button["data-key"]
        mode, readings = targets[key]
        case = cases[int(button["data-record"])]
        assert case["m"] == 0 and case["code"] == "L2/" + key and case["first"]
        pictures.add(case["steps"][0]["ip"])
        probe, = [s for s in case["steps"] if s["tool"] == "probe"]
        receipt = json.loads(observations[probe["receipt"]])
        assert receipt["mode"] == mode and receipt["status"] == "measured"
        assert all(format(receipt[field], "g") in button["data-receipt"] for field in readings)
        clip = probe["clip"]
        assert button["data-clip"] == f"../motion/{clip[:2]}/{clip}.mp4"
    assert len(pictures) == 1 and None not in pictures
    branches = [("G03", 1.360, "scan", "interval_mm", 10),
                ("G07", 1.735, "weigh", "mass_g", 180)]
    for key, depth, action, value, target in branches:
        sample = [x for x in cases if x["code"] == "L2/" + key]
        assert len(sample) == 4 and all(x["first"] for x in sample)
        for case in sample:
            first, second = [json.loads(observations[s["receipt"]])
                             for s in case["steps"] if s["tool"] == "probe"]
            assert first["mode"] == "press" and first["depth_mm"] == depth
            assert second["mode"] == action and abs(second[value] - target) < 0.05
    print("RUA    D5 single-action clips and readings, G03/G07 feedback branches verified")


def verify_tactile(replay_path):
    data = rows(M / "四模型逐组明细.csv")
    steps = rows(M / "steps.csv")
    bank = json.loads((M / "d5-bank.json").read_text(encoding="utf-8"))
    refs = json.loads((M / "replay-manifest.json").read_text())
    assert {r[c] for r in steps for c in ("输入图像路径","返回图像路径","回放视频路径") if r[c]} == set(refs)
    if replay_path:
        with zipfile.ZipFile(replay_path) as z:
            assert set(refs) == set(z.namelist())
            for name, sha in refs.items():
                assert hashlib.sha256(z.read(name)).hexdigest() == sha, name
    logs = (ROOT / "docs/reports/logs.html").read_text(encoding="utf-8")
    cases, observations, *_ = json.loads(logs.split('id="data">')[1].split("</script>")[0])
    verify_examples(cases, observations)
    assert len(cases) == len(data) == 1320 and len(steps) == sum(len(x["steps"]) for x in cases) == 4835
    assert sum(int(x["有效尝试次数"]) for x in data) == 1369
    models = list(grouped(data, "模型"))
    assert len(models) == 4 and all(x.startswith(n) for x, n in zip(models, MODELS))
    clips = {}
    for step in steps:
        if not step["回放视频路径"]:
            continue
        task = step["层级或条件"] + "/" + step["题号"]
        key = (step["模型"], task, int(step["轮次"]), int(step["步骤"]))
        assert key not in clips
        clips[key] = step
    assert len(clips) == 1764
    for row, case in zip(data, cases):
        assert (row["工单"],row["模型"],int(row["首次通过数"]),int(row["最终通过数"])) == (
            case["code"],models[case["m"]],case["first"],case["last"])
        for action in case["steps"]:
            if "clip" not in action:
                continue
            step = clips.pop((row["模型"], case["code"], action["tr"], action["n"]))
            assert action["tool"] == step["工具"]
            assert json.loads(action["arg"]) == json.loads(step["参数与公开依据"])
            assert action["clip"] == Path(step["回放视频路径"]).stem
    assert not clips
    media = ROOT / "docs/motion"
    expected = {Path(name).name: sha for name, sha in refs.items() if name.endswith(".mp4")}
    assert len(expected) == len(list(media.glob("*/*.mp4"))) == 1255
    for name, sha in expected.items():
        assert hashlib.sha256((media / name[:2] / name).read_bytes()).hexdigest() == sha, name
    assert all(len(g)==4 and len({x["模型"] for x in g})==4 for g in grouped(data, "工单").values())
    d5 = [x for x in data if x["任务"]=="D5新版"]
    m1 = "D5首轮·首测方法正确"
    v1 = "D5首轮·首测读数有效"
    m2 = "D5首轮·条件次测正确"
    common = {k for k, g in grouped(d5, "工单").items() if passed(g, m1)==4}
    feedback = {k for k, g in grouped(d5, "工单").items()
                if k in common and g[0]["条件"]=="双步签样" and passed(g, v1)==4}
    assert (len(common),len(feedback)) == (45,17)
    results = []
    for idx, (model, group) in enumerate(grouped(data, "模型").items()):
        regular = [x for x in group if x["条件"] not in CONTROLS]
        assert len(group)==len({x["工单"] for x in group})==330 and len(regular)==270
        def pick(task):
            return [r for r in regular if r["任务"]==task]
        active = pick("D5新版")
        double = [x for x in active if x["条件"]=="双步签样"]
        single = [x for x in active if x["条件"]=="单步目标"]
        assert (len(double),len(single))==(36,18)
        assert len(pick("D5")) == 36
        assert passed(pick("D5")) == [36, 34, 33, 33][idx]
        assert passed(double) == [33, 19, 20, 19][idx]
        actual = [x for x in active if bank[x["配对题号"]]["expected"] == x["首轮提交"]]
        assert all(r in actual for r in active if int(r["首次通过数"]))
        g03 = next(i for i,x in enumerate(cases) if x["m"]==idx and x["code"]=="L3/G03")
        cases_all = []
        for x in steps:
            if x["题号"]!="G03" or x["层级或条件"]!="L3" or x["模型"]!=model:
                continue
            receipt=json.loads(x["设备回执"])
            if receipt["status"] in ("measured","miss","sealed"):
                cases_all.append(dict(step=int(x["步骤"]),score=int(x["单步分"]),why=x["扣分原因"],
                                      receipt={k:v for k,v in receipt.items() if k in
                                      ("mode","hold_N","depth_mm","mass_g","interval_mm","answer","reason")}))
        assert len(cases_all)==3
        stats = {
            "name":MODELS[idx],"model":model, "first":passed(regular), "retry":passed(regular,"最终通过数"),
            "all":passed(group), "control":passed(group)-passed(regular),
            "d5":passed(active), "d9":passed(pick("D9")), "d10":passed(pick("D10")),
            "basic":passed([r for r in regular if r["实验批次"]=="基础测评"]),
            "ability":[passed(double,m1),passed(single,m1),passed([r for r in active if r["工单"] in common],v1),
                       passed([r for r in active if r["工单"] in feedback],m2),passed(regular)],
            "correct":len(actual),"level":[passed([x for x in active if x["层级"]==l]) for l in ("L1","L2","L3")],
            "tokens":passed(regular,"首轮Token"), "minutes":round(sum(float(r["首轮累计秒"]) for r in regular)/60,1),
            "case":g03,"measure":cases_all
        }
        assert stats["first"] == sum(stats[t] for t in ("basic","d5","d9","d10"))
        results.append(stats)
    assert [x["first"] for x in results]==[247,226,224,221]
    assert [x["retry"] for x in results]==[248,234,236,230]
    assert sum(x["correct"]-x["d5"] for x in results)==29
    print("RUA    330 matched tasks x 4 models / 1,369 attempts / 4,835 steps")
    for x in results:
        print(f"       {x['name']:9} {x['first']}/270   with retries {x['retry']}/270   D5 {x['d5']}/54")
    return results


def verify_video():
    wrist = rows(V/"右腕23帧差异.csv")
    totals = wrist.pop()
    assert totals["帧号"]=="均值" and [int(x["帧号"]) for x in wrist]==list(range(34,57))
    diff = []
    for key in list(totals)[2:]:
        value=mean(float(x[key]) for x in wrist)
        assert abs(value-float(totals[key]))<1e-5
        diff.append(round(value,2))
    assert diff==[64.48,10.94,63.81,2.95,1.82]
    census = grouped(rows(V/"视频参数.csv"),"组别")
    assert all(len(census[g])==3 and all(int(r["解码画面帧数"])==n for r in census[g])
               for g,n in [("A",115),("O",115),("B",120)])
    frames = grouped(rows(V/"早餐-五路逐帧灰度差.csv"),"来源")
    windows = grouped(rows(V/"早餐-四时窗统计.csv"),"来源")
    assert [len(g) for g in frames.values()]==[1143,1143,1170,1170,1170]
    curves = []
    for name, seq in frames.items():
        vals = [(float(x["原始显示时间戳_s"]),float(x["相邻像素平均灰度差"])) for x in seq]
        def window(t):
            return median(v for ts,v in vals if t-.5<=ts<t+.5)
        points = [window(t) for t in (6,19,30,37)]
        for sample,v in zip(windows[name],points):
            assert abs(float(sample["相邻像素平均灰度差_中位数"])-v)<1e-6
        curves.append({"key":[round(z,2) for z in points],"ratio":round(points[-1]/points[0],2),
                       "trend":[round(window(i+.5),4) for i in range(38)]})
    assert [x["ratio"] for x in curves]==[.95,.96,4.45,4.55,1.17]
    times = []
    for seq in grouped(rows(V/"三路台面与检测带.csv"),"source").values():
        first = next(a for a,b in zip(seq,seq[1:]) if 35<=float(a["PTS_s"])<float(b["PTS_s"])<=37 and
                     min(float(a["dark_fraction"]),float(b["dark_fraction"]))>.2)
        times.append(float(first["PTS_s"]))
    assert [round(x,2) for x in times]==[35.87,35.77,36.51]
    pivots = rows(V/"转轴中心-15帧像素偏差.csv")
    def errors(mode):
        for p in pivots:
            a,b = [[float(p[prefix+"_"+k]) for k in ("x","y")] for prefix in ("ref",mode)]
            assert abs(math.dist(a,b)-float(p[mode+"_px"])) < .02
        return [float(r[mode+"_px"]) for r in pivots]
    before, after = errors("before"), errors("after")
    improved = sum(a>b for a,b in zip(before,after))
    assert (len(before),round(mean(before),1),round(mean(after),1),improved)==(15,44.8,12.4,13)
    print(f"VIDEO  wrist MAE {diff} / texture ratios {[x['ratio'] for x in curves]}")
    print(f"       crossing times {times} / pivot {mean(before):.1f} to {mean(after):.1f} px ({improved}/15)")
    return {"wrist":diff,"curves":curves,"times":times,
            "pivot":[[int(float(r["frame"])),a,b] for r,a,b in zip(pivots,before,after)]}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write",action="store_true",help="regenerate the website data")
    p.add_argument("--replays",type=Path,help="also verify the optional step-replays.zip")
    args=p.parse_args()
    if not __debug__:
        raise SystemExit("Run Python without -O to enable checks.")
    if args.write and not (M.is_dir() and V.is_dir()):
        p.error("Rebuilding requires the complete repository.")
    # Downloads of individual studies carry only that study's metrics and inputs.
    result={}
    if M.is_dir():
        from studies import verify_studies
        result["agents"]=verify_tactile(args.replays)
        verify_studies(args.write)
    elif args.replays:
        p.error("--replays requires the MaterialSense package")
    if V.is_dir():
        from media_check import check_comparisons
        result["video"]=verify_video()
        check_comparisons()
    if not result or (args.write and len(result)!=2):
        p.error("Missing project data. Rebuilding requires the complete repository.")
    code="window.metrics = "+json.dumps(result,ensure_ascii=False,indent=2)+";\n"
    if args.write:
        OUT.parent.mkdir(exist_ok=True,parents=True)
        OUT.write_text(code,encoding="utf-8")
    assert OUT.read_text(encoding="utf-8")==code, "web data differs, run with --write to rebuild"
    print("OK     archived observations match the website data")
