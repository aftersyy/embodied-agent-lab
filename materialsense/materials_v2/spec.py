"""Matched object inspection challenge. Public text is built without private targets."""

import itertools
import json
import random

from concept_v2.design import BANK

NAMES = {
    "D1": "轻重与软硬",
    "D2": "跨形态比对",
    "D3": "视触纠偏",
    "D4": "复合支承",
    "D5": "两步鉴别",
    "D6": "证据边界",
    "D7": "双指搬运",
}
LEVELS = {"L1": "技能决策", "L2": "参数探索", "L3": "分段运动"}
FORMS = ["cup", "handle", "rest"]
SKINS = ["milk", "wood", "leather"]
CURVES = [(0.8, 1000), (1.2, 2000), (0.8, 3000), (0.96, 5000)]


def sample(i, m, soft=True, p=6, axis="X", skin=None, x=0):
    return dict(
        shape=FORMS[i % 3],
        skin=skin or SKINS[i % 3],
        m=m,
        k=500 if soft else 4000,
        h=1.2,
        p=p,
        axis=axis,
        x=x,
    )


def profile(s):
    return [s["m"], s["p"], "S" if s["k"] == 500 else "H"]


def hypotheses(c, dims):
    target = profile(c["objects"]["A"])
    return sorted(
        [
            name
            for name, row in c["book"].items()
            if all(row[i] == target[i] for i in dims)
        ]
    )


def eqcode(a, b, dims):
    return "".join(
        ("Y" if abs(a["m"] - b["m"]) <= 12 else "N")
        if d == "M"
        else (
            "Y" if a["p" if d == "T" else "k"] == b["p" if d == "T" else "k"] else "N"
        )
        for d in dims
    )


def make(seed=376021):
    gen = random.Random(seed)
    cases = {}

    def codes(n):
        return gen.sample(list("ACEHKNRSTVWZ"), n)

    def add(f, n, budget, task, objects, expected, **kw):
        key = f + "-%02d" % n
        cases[key] = dict(
            source_id=key,
            family=f,
            block=n,
            budget=budget,
            task=task,
            objects=objects,
            expected=expected,
            **kw,
        )

    for i, (m, soft) in enumerate(
        [(260, False), (140, False), (211, True), (190, True)]
    ):
        a = sample(i, m, soft, axis="XY"[i % 2])
        add(
            "D1",
            i + 1,
            2,
            "测定质量和底垫类别。≥200g为重W，否则轻L。依次连写重量与底垫字母（如 LS）。两项都须实测。",
            {"A": a},
            ("W" if m >= 200 else "L") + profile(a)[2],
        )
    for i, (m1, m2, t1, t2, s1, s2, dims) in enumerate(
        [
            (223, 235, 6, 10, 0, 0, "MC"),
            (214, 227, 6, 6, 1, 0, "MT"),
            (181, 170, 10, 6, 1, 1, "CT"),
            (228, 210, 6, 10, 1, 0, "TM"),
        ]
    ):
        a = sample(i, m1, s1, t1, axis="XY"[i % 2], x=-73)
        b = sample(i + 1, m2, s2, t2, axis="YX"[i % 2], x=73)
        add(
            "D2",
            i + 1,
            4,
            f"左A与右B造型不同。仅比较 {dims} 两项，逐项匹配写Y、不匹配写N，按指定顺序连写两字母。M质量差≤12g匹配，C底垫同类匹配，T触纹节距同档匹配。两件各自的两项均须测到。",
            dict(A=a, B=b),
            eqcode(a, b, dims),
            dims=dims,
        )
    for i, (form, outer, heavy) in enumerate(itertools.product(range(2), repeat=3)):
        skin = [["milk", "metal"], ["plastic", "wood"]][form][outer]
        m = [[250, 460], [110, 230]][form][heavy]
        cut = [350, 170][form]
        add(
            "D3",
            i + 1,
            1,
            f"先调用 prior，仅根据图像选最像的外观并预估轻L/重W（阈值 {cut}g，达到阈值算重），再做一次物理检验，提交实测质量等级 L 或 W。初判可错但必须先记录，须取得有效称重。",
            dict(A=sample(form, m, False, skin=skin, axis="XY"[form])),
            "W" if heavy else "L",
            skin=skin,
            core=["轻型", "重型"][heavy],
            conflict=bool(outer != heavy),
            pair=FORMS[form],
            cut=cut,
        )
    for i, (h, k) in enumerate(CURVES):
        a = sample(i, 200, axis="YX"[i % 2])
        a.update(h=h, k=k)
        names = codes(4)
        book = {name: [hh, kk / 1000] for name, (hh, kk) in zip(names, CURVES)}
        add(
            "D4",
            i + 1,
            3,
            "识别复合底垫盲码。须在实测 0.95–1.85N 和 2.05–4.2N 各至少按一次，两档证据须能唯一鉴别。公开参考 [接合深度h毫米,附加刚度K牛/毫米] 为 "
            + json.dumps(dict(sorted(book.items())))
            + "。压深 d=F（F≤h），否则 d=h+(F-h)/(1+K)。每次按实测 F 换算，深度容差 ±0.018mm。提交唯一字母。",
            dict(A=a),
            names[i],
            curves=book,
        )

    def text(book):
        return (
            "公开签样 [质量g,节距mm,底垫类别] "
            + json.dumps(dict(sorted(book.items())))
            + "。按测到的列核对，其他列未知。"
        )

    for i, (_, title, _, _, rows) in enumerate(BANK):
        specs = [[r[2], 10 if r[3] == 6 else 6, "S" if r[4] else "H"] for r in rows]
        # Fix the key and orientation per object family. No changes between hidden branches.
        labels = codes(4)
        book = dict(zip(labels, specs))
        idx = list(range(4))
        gen.shuffle(idx)
        for j, sel in enumerate(idx):
            m, p, soft = specs[sel]
            a = sample(i, m, soft == "S", p, axis="YXX"[i])
            add(
                "D5",
                4 * i + j + 1,
                2,
                "两次检测内唯一确定签样。"
                + text(book)
                + "先选能让所有可能分支都可解的测量，再按观测选第二次。提交唯一签样字母。两次观测仍兼容多个编码时，猜中也不通过。",
                dict(A=a),
                labels[sel],
                book=book,
                group=title,
                pivot=[0, 1, 2][i],
            )
    for i in range(4):
        names = codes(5)
        main = [180 + 20 * i, 6 if i % 2 else 10, "SH"[i % 2]]
        alt = [main[0] + 15, 16 - main[1], "HS"[i % 2]]
        # Each property matters. Two constructions can have identical measurable responses.
        rows = [main] + [
            [alt[k] if j == k else main[k] for k in range(3)] for j in range(3)
        ]
        rows.append(rows[0 if i in (0, 3) else 1])
        book = dict(zip(names, rows))
        a = sample(i, main[0], main[2] == "S", main[1], axis="XY"[i // 2])
        same = sorted(k for k, r in book.items() if r == main)
        add(
            "D6",
            i + 1,
            3,
            "判断能否唯一确认内芯。不同内芯可能在全部可测属性上相同。"
            + text(book)
            + "列出全部相容盲码，唯一时交一个字母，无法区分时按字母排序用+连接，如 A+C。必须有足以排除其余编码的测量，不可凭外观排除。",
            dict(A=a),
            "+".join(same),
            book=book,
            ambiguous=len(same) > 1,
            hidden_construction=gen.choice(same),
        )
    for i, (m, mu, cap, x, y, skin) in enumerate(
        [
            (115, 0.83, 1.85, 78, -23, "wood"),
            (175, 0.71, 2.3, -78, 28, "milk"),
            (215, 0.57, 3.1, -76, -33, "plastic"),
            (285, 0.55, 3.95, 75, 22, "metal"),
        ]
    ):
        add(
            "D7",
            i + 1,
            8,
            f"双指搬运。先在起点开指就位，取得托盘称重，再夹持搬到青框中心 ({x},{y})mm，松开并抬手。标签给出侧面摩擦系数 {mu}，单指峰值严禁超过 {cap}N。静态所需单指力约 m(kg)×9.81/(2×摩擦系数)，运动留裕量。双指须共同提起≥18mm，离起点35mm外仍共同夹持且离台≥15mm，终点误差≤5mm，物体直立静止，开口≥32且手抬至Z≥30。最终返回 delivered 并提交称重的整数克数（只写数字）才算通过。",
            dict(A=dict(m=m, mu=mu, skin=skin, shape="parcel", x=0)),
            str(m),
            goal=[x, y],
            cap=cap,
        )
    return cases


def prompt(c, level):
    t = c["task"]
    if c["family"] == "D7":
        t += " 起点提柄中心(0,0,0)，宽24mm。称重只在空手、指间距≥32mm、指令中心距原点≤5mm时返回。最多8次运动，先确认称重反馈再夹持。超过夹力上限或倾倒立即停机。"
        if level == "L1":
            return (
                t
                + " approach 开指就位称重。随后选一档搬运技能（自动提30mm，横移，缓降释放）。gentle、regular、firm、strong 对应约 1.15、1.72、2.4、3.1N/指，动态峰值可能高约0.1–0.5N。"
            )
        if level == "L2":
            return (
                t
                + " approach 先开指就位称重，其他字段在该步不生效。carry 自定单指力、沿Y夹持偏移、提起高度、水平速度，控制器按标定开口闭合及落放，动态峰值可能高约0.1–0.5N。"
            )
        return t + (
            " 直接控制食指和中指的夹持中心，起始command=[0,0,40,0,42]。每段[Δx,Δy,Δz,Δyaw,绝对净开口W,毫秒]，前四项对上一指令累加。末端限|x|≤115，|y|≤85，Z=-4..55，|yaw|≤12°，W=18..48mm，每段100..2000ms。"
            "W由两指FFJ4及MFJ4反向转动实现，24mm刚好碰到，标定静夹力约0.76×(24-W)N/指，峰值可能再高0.1–0.5N。初始下移至Z0称重。保持Z0夹紧，平稳提起及横移，降至Z约1后放开。各段宜缓动约700–1200ms。每次最多7段，末尾有260ms静置并返回双指力与物体相对位置。无自动夹持、搬运或复位。"
        )
    t += f" 每次测量耗1点（含未读到有效信号），共{c['budget']}点。除称重键外只检测顶部方形覆膜。图右为+X，上为+Y。"
    if c["family"] not in ("D4", "D3"):
        t += " 底垫须在1.55–4.2N按压，实测 F 牛和 d 毫米满足 d=1.2+(F-1.2)/(1+K)，软S的K=0.5，硬H的K=4，容差±0.04mm。"
    if c["family"] in ("D2", "D5", "D6"):
        t += " 触纹位于覆膜下，表面印线仅指示走向。垂直于印线扫纹，峰间距 interval_mm 即节距（6或10mm，容差±0.7mm）。沿线扫没有有效周期。扫纹仅算节距，不计底垫。"
    t += " 只有 measured 且工况符合才记证据。任何越界、预算外请求或停机都判失败，停机后直接交最佳答案。"
    if level == "L1":
        return (
            t
            + " 固定技能 weigh 按青色称重键，soft/mid/deep 分别约0.7/1.45/2.4N按压，scanX/scanY 沿X或Y轴扫36mm，自动移位和调力。"
        )
    if level == "L2":
        return (
            t
            + " 自定位置与工况，自动移位和调力。角度0°为+X，90°为+Y，偏移垂直于方向，0在中央。称重建议1N。扫纹以中心为中点，建议全长36mm、1.1N、20mm/s。非扫纹时长度与速度不生效。"
        )
    centres = {k: [s["x"], 0] for k, s in c["objects"].items()}
    return t + (
        " 直接控制食指。中心XY毫米"
        + json.dumps(centres)
        + "；各自青色称重键在同X、Y=-66。初始command=[0,0,20,0,0]。每段[Δx,Δy,Δz,Δyaw,食指FFJ3绝对角度,毫秒]，前四项对上一command累加，Z=0接触，向下为负。|x|≤110，|y|≤94，Z=-4..45，|yaw|≤10°，FFJ3=-5..12°。每段80–2300ms。"
        " 每次1至7段，read指定一次末端采样。手不自动抬起、移位、调力或复位。免费state仅用于移动到Z≥4的空中点。换位先竖直抬到Z≥8再平移。称重在键中心Z约-1.2，常规底垫深按中央Z约-1.95。复合试验中档可试-1.34，高档可试-2.0。下压后追加≥350ms零位移静置段。"
        " 扫纹需先到距中心约18mm起点，下压至Z约-1.65，静置，再将最后一段设为水平匀速跨中心扫约36mm，宜用1600ms，接触>0.10N的采样占比须≥75%，限方区±25mm。超过4.8N停机。以实际状态和读数为准。"
    )
