"""Build an offline timeline, synchronised to the frames in session.mp4."""

import json
from html import escape
from pathlib import Path

from live.match import write_json
from live.view import fmt, stamp, step_title

HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>材料签样匹配 · 本局回放</title>
<style>
*{box-sizing:border-box}
body{margin:0;color:#112f34;background:#edf3f1;font:15px/1.55 -apple-system,"PingFang SC",sans-serif}main{margin:auto;width:min(96%,1680px);padding:25px 0}
header,.row,nav{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header{margin-bottom:20px}h1,h2,p{margin:0}h1{font-size:27px;letter-spacing:-.7px}h2{font-size:18px}.sub{font-size:13px;color:#53696a}
strong{color:#00765f}header strong{font:700 13px ui-monospace,monospace;letter-spacing:1.2px}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(327px,27%);gap:18px;align-items:start}
video{width:100%;aspect-ratio:1376/832;display:block;background:#0c272e;border-radius:12px}
a{color:#006759;text-decoration:none;padding:7px;border-bottom:1px solid #abc7bb}
aside,.last{border-radius:14px;background:white;padding:18px;box-shadow:0 2px 8px #123b3208}
aside{padding:16px}#cards{overflow-y:auto;max-height:calc(100vh - 222px);padding:5px 3px}
button{font:inherit;border:1px solid #d5e3de;cursor:pointer;color:inherit;text-align:left;background:white;padding:6px 11px;border-radius:9px}
button:hover{border-color:#008366}button.active{border-color:#058769;background:#e4f5ee}
.card{display:block;width:100%;margin-top:8px;padding:12px;font-size:14px}
.card p{margin:6px 0}.card .sub{font-size:12px}.tag{background:#0a725e;padding:7px 15px;border-radius:14px;color:white;font-weight:600}
.controls{padding:11px 0}.last p{margin-top:8px}.time{font:13px ui-monospace,monospace;color:#556b6b}
small{color:#53696a}footer{margin-top:16px;color:#53696a;font-size:13px}
@media(max-width:980px){.grid{grid-template-columns:1fr}#cards{max-height:none}main{width:95%}h1{font-size:23px}}
</style></head>
<body><main>
<header><div><strong>TACTILE LAB　/　CODEX　×　GPT-6.3 ASTRA</strong><h1>材料签样匹配 · 本局回放</h1></div><nav><a href="session.mp4">完整录像</a><a href="run.json">决策与读数</a><a href="grade.json">独立复核</a></nav></header>
<div class="grid"><section>
<video controls playsinline preload="metadata" poster="step-01.jpg" id="movie" src="session.mp4"></video>
<div class="row controls"><button onclick="jump(0)">从头播放</button><nav><span class="sub">播放速度</span>
<button onclick="speed(this,1)" class="active">1×</button><button onclick="speed(this,1.5)">1.5×</button><button onclick="speed(this,2)">2×</button><button onclick="speed(this,3)">3×</button></nav></div>
<div class="last"><div class="row"><h2>__RESULT__</h2><span class="tag">__STATS__</span></div><p>__CONCLUSION__</p><p class="sub">合格条件为支承位移差 ≤ 0.10 mm，滑动段切向力与法向力之比相差 ≤ 0.04。录像展示主试验，独立复核在提交后执行。</p></div>
</section>
<aside><div class="row"><h2>模型的操作决定</h2><small>点击跳到相应画面</small></div><div id="cards">__CARDS__</div></aside></div>
<footer>uni-robot-agent 0.2.0　·　Codex App Server　·　MuJoCo 3.3.7　·　Panda + Shadow Hand 食指　·　1.5 N　·　记录仅含公开指令、实测信号与结论。</footer>
</main><script>
const v=document.getElementById("movie"), all=Array.from(document.querySelectorAll(".card")),panel=document.getElementById("cards");
function jump(s){v.currentTime=Number(s);v.play().catch(()=>{})}
function speed(btn,x){v.playbackRate=x;for(const el of btn.parentElement.querySelectorAll("button"))el.classList.toggle("active",el===btn)}
let current=-1;
v.ontimeupdate=()=>{const i=all.filter(x=>Number(x.dataset.at)<=v.currentTime).length-1;if(current===i)return;current=i;all.forEach((a,n)=>a.classList.toggle("active",i===n));if(i>=0&&panel.scrollHeight>panel.clientHeight&&!panel.matches(':hover')){let r=all[i].getBoundingClientRect(),b=panel.getBoundingClientRect();if(r.bottom>b.bottom||r.top<b.top)panel.scrollTop+=r.top-b.top-8}};
</script></body></html>"""


def make_review(folder):
    run = json.loads((folder / "run.json").read_text())
    events = [json.loads(x) for x in (folder / "events.jsonl").read_text().splitlines()]
    rows = {r["step"]: r for r in run["actions"]}
    run["public_decisions"] = [
        e for e in events if e["type"] in {"observe", "decision", "submit"}
    ]
    write_json(folder / "run.json", run)
    cards = []
    for e in events:
        if e["type"] == "observe":
            cards.append(
                f'<button class="card" data-at="{e["s"]}" onclick="jump(this.dataset.at)"><div class="row"><strong>观察</strong><span class="time">{stamp(e["s"])}</span></div>'
                f'<p>读取验样规则、已有记录和剩余预算。</p><div class="sub">工具记录　·　余 {e["remaining"]} 点</div></button>'
            )
            continue
        if e["type"] not in ["decision", "submit"]:
            continue
        row = rows.get(e.get("step"))
        info = "已提交，结束探索"
        if row:
            info = fmt(row.get("compression_mm")) + " mm"
            if "ratio" in row:
                info += "　·　力比 " + fmt(row["ratio"], 4)
            if row["status"] != "measured":
                info = "接触不可靠"
            info += "　·　余 " + str(row["remaining"]) + " 点"
        t = e["s"]
        cards.append(
            f'<button class="card" data-at="{t}" onclick="jump(this.dataset.at)"><div class="row"><strong>{escape(step_title(e))}</strong><span class="time">{stamp(t)}</span></div><p>{escape(e["intent"])}</p><div class="sub">{info}</div></button>'
        )
    v = run["verdict"]
    result = (
        "模型提交 "
        + v["submitted"]
        + ("，匹配正确" if v["correct"] else "，正确结论为 " + v["correct_answer"])
    )
    stats = f"{len(rows)} 次触探　·　{v['spent']} / 14 点"
    html = (
        HTML.replace("__RESULT__", escape(result))
        .replace("__STATS__", stats)
        .replace("__CARDS__", "".join(cards))
        .replace("__CONCLUSION__", escape(run["answer"] or run["submission"]["intent"]))
    )
    (folder / "review.html").write_text(html)


if __name__ == "__main__":
    import sys

    make_review(Path(sys.argv[1]))
