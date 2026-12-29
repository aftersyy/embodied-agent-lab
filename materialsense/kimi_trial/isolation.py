"""Fail closed on input from outside one freshly initialized simulation episode."""

import json
import re

from materials_v2.run import d

from .neutral import PINS, config_hashes, digest


class Failure(Exception):
    """Messages must be safe to log, without request data or credentials."""


def check(ok, reason):
    if not ok:
        raise Failure(reason)


def check_pins(t):
    pins = json.loads(getattr(t, "protocol_path", PINS).read_text())
    key = t.level + "/" + t.case["source_id"]
    check(key in pins and config_hashes(t.config) == pins[key], "公开任务指纹不同")
    check(
        t.prompt == t.config["prompt"]
        and d.digest(t.path / "board.jpg") == pins[key]["board"],
        "初始画面或题面变化",
    )


def wire_schema(s):
    # The pinned Codex version strips these bounds from provider schemas.
    # The original bounds remain enforced by the local JSON Schema validator.
    if isinstance(s, dict):
        return {
            k: wire_schema(v)
            for k, v in s.items()
            if k not in {"minLength", "maxLength", "minimum", "maximum", "maxItems"}
        }
    if isinstance(s, list):
        return [wire_schema(v) for v in s]
    return s


def tools_for(t):
    return [
        {
            "type": "function",
            "name": s["name"],
            "description": s["description"],
            "strict": False,
            "parameters": wire_schema(s["inputSchema"]),
        }
        for s in t.config["tools"]
    ]


def image(path):
    return {"type": "input_image", "image_url": d.image_url(path), "detail": "high"}


def initial(t):
    return [
        {
            "type": "message",
            "role": role,
            "content": [{"type": "input_text", "text": text}]
            + ([image(t.path / "board.jpg")] if role == "user" else []),
        }
        for role, text in [
            ("developer", t.config["base"]),
            ("developer", t.config["developer"]),
            ("user", t.prompt),
        ]
    ]


def clean_id(it, prefix):
    result = dict(it)
    if "id" in result:
        check(
            bool(
                re.fullmatch(prefix + r"_[A-Za-z0-9_-]{1,150}", str(result.pop("id")))
            ),
            "输入项标识不规范",
        )
    return result


def own_output(item):
    # Codex serializes omitted optional properties as null, and drops completed
    # status on streamed items. Compare the same ID, roles and content.
    fields = {
        k: v
        for k, v in item.items()
        if v is not None
        or k
        not in {"content", "encrypted_content", "phase", "status", "id", "end_turn"}
    }
    if fields.get("status") == "completed":
        del fields["status"]
    if fields.get("type") == "reasoning":
        fields.setdefault("summary", [])
    if fields.get("type") == "message" and isinstance(fields.get("content"), list):
        fields["content"] = [
            {k: v for k, v in x.items() if not (k == "annotations" and v == [])}
            for x in fields["content"]
        ]
    return digest(fields)


def output_for(t, s):
    text = d.compact(s["reply"])
    if "jpg" not in s:
        return text
    path = t.path / s["jpg"]
    check(d.digest(path) == s["image_digest"], "反馈图像变化")
    return [{"type": "input_text", "text": text}, image(path)]


class Gate:
    """Created once per client launch. No global session, prior conversation or shared cache."""

    def __init__(self):
        self.origins = set()
        self.calls = {}
        self.prefix = None

    def received(self, item):
        kind = item.get("type")
        if kind == "reasoning" or (
            kind == "message" and item.get("role") == "assistant"
        ):
            self.origins.add(own_output(item))
        if kind == "function_call":
            args = item["arguments"]
            args = json.loads(args) if isinstance(args, str) else args
            cid = item["call_id"]
            identity = digest([item["name"], args])
            check(self.calls.get(cid, identity) == identity, "调用标识重复")
            self.calls[cid] = identity

    def verify(self, body, t):
        check_pins(t)
        check(
            not body.get("instructions")
            and not body.get("previous_response_id")
            and not body.get("conversation"),
            "额外指令或会话引用",
        )
        tools = tools_for(t)
        check(body.get("tools") == tools, "工具描述或参数与本题不符")
        items = body["input"]
        check(
            [clean_id(x, "msg") for x in items[:3]] == initial(t),
            "额外消息或初始输入不符",
        )
        prefix = digest(items[:3])
        check(self.prefix is None or prefix == self.prefix, "初始上下文发生变化")
        self.prefix = prefix
        cursor = 0
        waiting = False
        seen = set()
        for item in items[3:]:
            kind = item.get("type")
            if kind in ("reasoning", "message"):
                h = own_output(item)
                check(h in self.origins and h not in seen, "非本次服务返回的消息")
                seen.add(h)
                continue
            check(cursor < len(t.steps), "调用历史过长")
            s = t.steps[cursor]
            cid = s["id"]
            check(item.get("call_id") == cid, "不属于本次尝试的调用标识")
            if not waiting:
                check(
                    kind == "function_call" and item.get("name") == s["tool"],
                    "工具名称或顺序不符",
                )
                check(
                    set(item)
                    <= {"type", "id", "name", "arguments", "status", "call_id"}
                    and item.get("status", "completed") == "completed",
                    "调用包含额外字段",
                )
                clean_id(item, "fc")
                args = item["arguments"]
                args = json.loads(args) if isinstance(args, str) else args
                check(
                    args == s["args"]
                    and self.calls.get(cid) == digest([s["tool"], args]),
                    "动作未由本轮模型发出",
                )
                waiting = True
            else:
                expected = {
                    "type": "function_call_output",
                    "call_id": cid,
                    "output": output_for(t, s),
                }
                check(clean_id(item, "fco") == expected, "工具反馈不属于本次尝试")
                waiting = False
                cursor += 1
        check(cursor == len(t.steps) and not waiting, "本局调用与反馈不完整")
        return 1 + sum("jpg" in s for s in t.steps)

    def record(self, t, out):
        # Minimal audit trail for future runs. No API key, image bytes, raw thought or reply text.
        stamp = {
            "request": len(t.metrics) + 1,
            "thread_sha256": t.runtime["thread_sha256"],
            "protocol": config_hashes(t.config),
            "own_steps": len(t.steps),
            "model": out["model"],
            "effort": out["reasoning"]["effort"],
            "body_sha256": digest(out),
            "input_sha256": digest(out["input"]),
            "tool_schema_sha256": digest(out["tools"]),
            "accepted": True,
        }
        with (t.path / "context-checks.jsonl").open("a") as f:
            f.write(json.dumps(stamp, sort_keys=True) + "\n")


class ReplayGate(Gate):
    """Never forward client-serialized auxiliary items. Reuse only this attempt's server items.

    The Responses adapter normalizes optional service fields. The original completed
    per-call output is authoritative, bound to its exact call ID and kept only in RAM.
    All initial items and tool exchanges go through the ordinary strict gate.
    """

    def __init__(self):
        super().__init__()
        self.buffer = []
        self.groups = []

    def on_done(self, item):
        self.buffer.append(item)

    def complete(self, response):
        items = response.get("output") or self.buffer
        self.buffer = []
        self.groups.append(items)

    def restore(self, body, t):
        allowed = {"reasoning", "message", "function_call"}
        source = [part for group in self.groups for part in group]
        check(
            all(
                x.get("type") in allowed
                and (x["type"] != "message" or x.get("role") == "assistant")
                for x in source
            ),
            "模型返回了未授权的内容类型",
        )
        ids = [x["call_id"] for x in source if x["type"] == "function_call"]
        check(ids == [s["id"] for s in t.steps], "服务回执与本次机器人动作不一致")
        pair_items = []
        for item in body["input"][3:]:
            kind = item.get("type")
            if kind in ("message", "reasoning"):
                check(
                    kind == "reasoning" or item.get("role") == "assistant",
                    "拒绝其他角色的消息",
                )
                # An adapter-generated ID or missing status is never sent to the provider.
                # Even a same-length substitution cannot alter the outgoing conversation.
                continue
            pair_items.append(item)
        if not self.groups:
            check(len(body["input"]) == 3, "开局不允许历史内容")
        for kind in ["message", "reasoning"]:
            check(
                sum(x.get("type") == kind for x in body["input"][3:])
                <= sum(x["type"] == kind for x in source),
                "额外响应项",
            )
        candidate = {**body, "input": body["input"][:3] + pair_items}
        count = super().verify(candidate, t)
        checked = list(candidate["input"][:3])
        i = 0
        for group in self.groups:
            observed = []
            for own in group:
                if own["type"] == "function_call":
                    checked.append(pair_items[i])
                    observed.append(pair_items[i + 1])
                    i += 2
                else:
                    check(own_output(own) in self.origins, "缺少本局服务输出")
                    checked.append(own)
            checked.extend(observed)
        check(i == len(pair_items), "工具回执数量不一致")
        return checked, count
