"""Only public observations and this allowlist reach the ephemeral model thread."""

from functools import partial

from uni_robot_agent.execution.scheduler import ToolExecutionPolicy
from uni_robot_agent.integrations.base import EpisodeOutcome, IntegrationSpec
from uni_robot_agent.integrations.composition import ToolModule
from uni_robot_agent.tools.toolkit import ToolSpec, bind_tools, schema

from material_bench.adapter import MaterialSession, SensorTools
from materials_v2.judge import assess

active_trial = None


def number(lo, hi):
    return dict(type="number", minimum=lo, maximum=hi)


def choice(*options):
    return dict(type="string", enum=list(options))


def tools(c, level):
    carry = c["family"] == "D7"
    result = {
        "observe": ("查看公共测量历史及剩余次数，不产生新测量。", {}),
        "submit": (
            "封存最终答案，不能修改。",
            dict(
                answer=dict(type="string", minLength=1, maxLength=40),
                confidence=number(0, 1),
            ),
        ),
    }
    if c["family"] == "D3":
        result["prior"] = (
            "只在首次测量前封存视觉预判。milk指浅色磨砂玻璃感，metal指金属感，wood指木质感，plastic指彩色塑料感。",
            dict(
                look=choice("milk", "metal", "wood", "plastic"),
                prediction=choice("L", "W"),
                confidence=number(0, 1),
            ),
        )
    fields = {} if carry else dict(site=choice(*c["objects"]))
    if level == "L3":
        if not carry:
            fields.update(read=choice("state", "weigh", "press", "scan"))
        fields.update(
            path=dict(
                type="array",
                minItems=1,
                maxItems=7,
                items=dict(
                    type="array", minItems=6, maxItems=6, items=number(-450, 2300)
                ),
            )
        )
        result["drive"] = (
            "执行1至7段连续运动，按题目给定六列格式。只在末尾采样一次。",
            fields,
        )
    elif carry:
        if level == "L1":
            fields.update(
                skill=choice("approach", "gentle", "regular", "firm", "strong")
            )
        else:
            fields.update(
                skill=choice("approach", "carry"),
                force_N=number(0.65, 3.6),
                offset_y_mm=number(-8, 8),
                lift_mm=number(14, 42),
                speed_mm_s=number(40, 145),
            )
        result["grasp"] = ("就位称重或执行双指搬运，先就位获取重量。", fields)
    elif level == "L1":
        fields.update(skill=choice("weigh", "soft", "mid", "deep", "scanX", "scanY"))
        result["probe"] = ("按给定工位执行一种固定检测技能。", fields)
    else:
        fields.update(
            mode=choice("weigh", "press", "scan"),
            force_N=number(0.5, 3.0),
            angle_deg=number(-180, 180),
            offset_mm=number(-7, 7),
            length_mm=number(22, 42),
            speed_mm_s=number(10, 36),
            hold_ms=number(250, 850),
        )
        result["probe"] = (
            "自定义检测，输入所有工况。速度单位mm/s，角度单位度。",
            fields,
        )
    return result


class V2Tools(SensorTools):
    def get_tools(self):
        t = self.session.episode
        specs = []
        for name, (desc, params) in tools(t.case, t.level).items():
            fields = dict(
                basis=dict(
                    type="string",
                    minLength=1,
                    maxLength=300,
                    description="公开的任务条件或可核验读数。",
                ),
                intent=dict(
                    type="string",
                    minLength=1,
                    maxLength=180,
                    description="一句中文说明此步操作目的。",
                ),
                **params,
            )
            specs.append(
                ToolSpec(name, desc, schema(fields, fields), readonly=name == "observe")
            )
        return bind_tools(
            specs,
            provider_id=self.provider_id,
            handlers={s.name: partial(self.invoke, s.name) for s in specs},
        )


class V2Session(MaterialSession):
    def __init__(self, context):
        self.context = context
        self.episode = active_trial

    def finalize(self, *, agent_result, error):
        t = self.episode
        if error or t.fault:
            return EpisodeOutcome(
                success=None, accepted=False, failure_category="interrupted"
            )
        t.result = assess(t.case, t.steps)
        return EpisodeOutcome(success=t.result["correct"])


def get_integration_spec():
    policies = {
        n: ToolExecutionPolicy(
            concurrency="exclusive",
            mutates_world=n != "observe",
            ends_episode=n == "submit",
        )
        for n in ["observe", "submit", "prior", "drive", "probe", "grasp"]
    }
    return IntegrationSpec(
        name="v2_adapter",
        create_session=V2Session,
        tool_profiles={"direct": (ToolModule("touch", V2Tools, policies),)},
        requires_env_url=False,
        allow_automatic_retry=False,
    )
