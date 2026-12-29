"""Credential-free status readout. No hidden model content or private parameters."""

import html
import json
import time

from .plan import NAMES, OUTPUT, TASKS


def read(p):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def view(f):
    root = OUTPUT / f
    rows = []
    latest = []
    for level, case in TASKS:
        p = root / "raw" / level / case
        if not p.is_dir():
            continue
        for a in list(p.glob("*/trace.json")):
            x = read(a)
            if not x:
                continue
            row = (
                level,
                case,
                int(a.parent.name),
                x["status"],
                (x.get("grade") or {}).get("correct"),
                len(x["steps"]),
                (x["runtime"].get("tokens") or {}).get("totalTokens", 0),
                x["duration"],
            )
            rows.append(row)
            w = x["steps"][-1] if x["steps"] else {}
            latest.append(
                (
                    a.stat().st_mtime,
                    row,
                    w.get("tool", "等待决策"),
                    w.get("args", {}).get("intent", ""),
                    w.get("reply", {}).get("status", ""),
                )
            )
    done = sum(1 for _ in (root / "tasks").glob("*.ok"))
    return done, rows, latest


def save():
    cards = []
    newest = []
    for f in ["astra", "kimi", "deepseek"]:
        if f == "astra":
            ds = read(OUTPUT / "evidence-astra.json")
            steps = sum(e["counts"]["steps"] for e in ds)
            n = 120
            extra = "上一轮主测已核验"
            tokens = sum(e["counts"]["tokens"] for e in ds)
        else:
            n, rows, latest = view(f)
            newest += [(a, f, *r) for a, *r in latest]
            tokens = sum(r[6] for r in rows if r[3] == "done")
            steps = sum(r[5] for r in rows)
            errors = len([r for r in rows if r[3] == "error"])
            extra = (
                "全部完成"
                if n == 120
                else "接口暂停，保留进度"
                if errors
                else "执行中"
                if rows
                else "等待认证和启动"
            )
        cards.append(
            f'<article><strong>{NAMES[f]}</strong><h2>{n} / 120</h2><progress value="{n}" max="120"></progress><p>{extra}</p>{steps:,} 步 · {tokens:,} Token</article>'
        )
    tr = []
    for stamp, f, row, tool, intent, status in sorted(newest, reverse=True)[:20]:
        level, case, k, stage, ok, n, _, _ = row
        label = (
            ("通过" if ok else "未通过")
            if stage == "done"
            else {
                "error": "接口暂停",
                "acting": "操作中",
                "deciding": "决策中",
                "setup": "初始化",
            }.get(stage, stage)
        )
        t = time.strftime("%H:%M:%S", time.localtime(stamp))
        tr.append(
            "<tr>"
            + "".join(
                "<td>" + html.escape(str(x)) + "</td>"
                for x in [t, f, level, case, k, n, tool, intent, status, label]
            )
            + "</tr>"
        )
    html_doc = (
        """<!doctype html><html lang="zh"><meta charset="utf-8"><meta http-equiv="refresh" content="8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>材料感知 · 实测进度</title><style>body{font:14px/1.65 -apple-system,sans-serif;margin:4% auto;padding:0 20px;background:#f0f5f7;color:#153346;max-width:1230px}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:15px}article,aside{background:white;padding:22px;border-radius:14px;border:1px solid #d7e4e8}h2{font-size:26px;margin:8px 0;color:#087665}progress{accent-color:#098475;width:100%}table{width:100%;border-collapse:collapse}th,td{white-space:nowrap;padding:9px;text-align:left;border-bottom:1px solid #e2ecee}td:nth-child(8){min-width:190px;white-space:normal}aside{overflow:auto}a{color:#087665}p{color:#4e6476}</style><h1>材料感知 · 实测进度</h1><p>每 8 秒刷新。每个模型 40 题 × 3 层，计数按同题尝试全部结束结算。Token 仅累计完整尝试。<a href="index.html">查看已核验的雷达图与逐步证据 ↗</a></p><section>"""
        + "".join(cards)
        + """</section><h3>近期动作与公开目的</h3><aside><table><tr><th>更新时间</th><th>模型</th><th>控制层</th><th>题号</th><th>尝试</th><th>步数</th><th>工具</th><th>公开目的</th><th>回执</th><th>状态</th></tr>"""
        + "".join(tr)
        + """</table></aside></html>"""
    )
    tmp = OUTPUT / ".progress.tmp"
    tmp.write_text(html_doc)
    tmp.replace(OUTPUT / "progress.html")


if __name__ == "__main__":
    save()
