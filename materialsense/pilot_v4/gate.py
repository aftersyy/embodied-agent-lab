"""V4 variant of the single-episode allow-list gate. Images only for D9."""

import json

from kimi_trial import isolation as iso
from kimi_trial.isolation import (
    check,
    clean_id,
    digest,
    image,
    output_for,
    own_output,
    tools_for,
)

from .protocol import check_pins


def initial(t):
    return [
        {
            "type": "message",
            "role": role,
            "content": [{"type": "input_text", "text": text}]
            + (
                [image(t.path / "board.jpg")]
                if role == "user" and t.config["board_digest"]
                else []
            ),
        }
        for role, text in [
            ("developer", t.config["base"]),
            ("developer", t.config["developer"]),
            ("user", t.prompt),
        ]
    ]


class Gate(iso.Gate):
    def verify(self, body, t):
        check_pins(t)
        check(
            not body.get("instructions")
            and not body.get("previous_response_id")
            and not body.get("conversation"),
            "额外指令或会话引用",
        )
        tools = tools_for(t)
        for tool in tools:
            for field in tool["parameters"]["properties"].values():
                if "enum" in field and all(isinstance(x, str) for x in field["enum"]):
                    field.setdefault("type", "string")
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
        return int(bool(t.config["board_digest"])) + sum("jpg" in s for s in t.steps)


class ReplayGate(iso.ReplayGate, Gate):
    def restore(self, body, t):
        # A provider may emit multiple actions in one output, even with parallel_tool_calls=false.
        # For verification pair each with its own receipt. Base.restore reconstitutes the exact
        # call group before sending any receipts, exclusively from this session's response.
        source = [
            x for group in self.groups for x in group if x["type"] == "function_call"
        ]
        if any(
            sum(x["type"] == "function_call" for x in group) > 1
            for group in self.groups
        ):
            calls, results, aux = [], {}, []
            for part in body["input"][3:]:
                kind = part.get("type")
                if kind == "function_call":
                    calls.append(part)
                elif kind == "function_call_output":
                    cid = part["call_id"]
                    check(
                        cid not in results and cid in {c["call_id"] for c in calls},
                        "重复或无请求反馈",
                    )
                    results[cid] = part
                else:
                    check(kind in {"message", "reasoning"}, "其他类型的消息")
                    aux.append(part)
            ids = [x["call_id"] for x in source]
            check(
                ids == [x["call_id"] for x in calls]
                and len(ids) == len(set(ids)) == len(results),
                "本局批量调用不符",
            )
            items = [x for c in calls for x in [c, results[c["call_id"]]]]
            body = {**body, "input": body["input"][:3] + aux + items}
        return super().restore(body, t)
