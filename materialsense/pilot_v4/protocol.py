"""Frozen D9/D10 pilot. Only public instructions and action receipts enter Codex."""

import csv
import json
from pathlib import Path
from types import SimpleNamespace

from kimi_trial.isolation import check
from materials_v3.bank import digest
from materials_v4 import host

ROOT = Path(__file__).resolve().parents[1]
V4 = ROOT / "output/benchmark/v4"
OUTPUT = V4.with_name("v4-trio")
BASE = "你是材料检测工位的机器人操作员。仅根据本次工单、提供的观测和本局工具回执完成任务，独立作答。"
GUIDE = "按题面和工具约定操作。每次只调用一个工具，收到回执后再决定下一步。需要 intent 时用一句话概括检测目的。最后必须调用 submit 提交，收到 sealed 后停止操作，仅回复「已提交」。"


def jobs():
    with (V4 / "plan/pilot.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({x["slot"] for x in rows}) == 156
    return rows


def make(row):
    cfg = {"task": row["task"], "key": row["key"], "mode": row["mode"], "fault": None}
    trial = host.Trial(SimpleNamespace(**cfg))
    check(digest(trial.public) == row["protocol"], "工单指纹不符")
    check(set(trial.public) <= host.OPEN_FIELDS[cfg["task"]], "开局字段超界")
    host.verify_public(trial.public)
    return cfg, trial


def prompt(o):
    return json.dumps(
        {k: v for k, v in o.items() if k not in ("tools", "image")},
        ensure_ascii=False,
        allow_nan=False,
    )


def tools(o):
    extra = {
        "probe": "intent: min length=1, max length=160.",
        "submit": ("pred_mm: >=0, <=3; set_N: >=0, <=3; " if "order" in o else "")
        + "confidence: >=0, <=1.",
    }
    return [
        {
            "type": "function",
            "name": name,
            "description": s["description"] + " Parameter constraints: " + extra[name],
            "inputSchema": s["input_schema"],
            "deferLoading": False,
        }
        for name, s in sorted(o["tools"].items())
    ]


def check_pins(t):
    from materials_v2.run import d

    o = t.env.public
    check(digest(o) == t.row["protocol"] and t.prompt == prompt(o), "开局指纹不符")
    photo = t.path / "board.jpg"
    check(
        (d.image_url(photo) if photo.exists() else None) == o.get("image"), "图片不符"
    )
    check(
        t.config
        == {
            "base": BASE,
            "developer": GUIDE,
            "prompt": t.prompt,
            "tools": tools(o),
            "board_digest": d.digest(photo) if photo.exists() else None,
        },
        "提示或工具不符",
    )
