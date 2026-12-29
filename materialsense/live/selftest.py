"""Only for an invisible local rendering test. No inference or public result."""


def test_driver(tools):
    def act(name, slot, purpose):
        return tools.call(name, {"sample": slot, "intent": purpose}).obs

    tools.call("observe")
    ref = act("slide", "A", "标定签样的位移与滑动力比，给候选提供共同的判定基准。")
    near = []
    for s in "BCDEF":
        r = act(
            "press", s, "在相同载荷下比较支承位移，检查这块试样是否满足第一项条件。"
        )
        if abs(r["compression_mm"] - ref["compression_mm"]) <= 0.10:
            near.append(s)
    assert len(near) == 2
    match = "NONE"
    for s in near:
        r = act("slide", s, "已满足位移要求，检查滑动阻力和签样的差距。")
        if abs(r["ratio"] - ref["ratio"]) <= 0.04:
            match = s
    act("submit", match, "设备自检，使用两项判据复核结果。")
