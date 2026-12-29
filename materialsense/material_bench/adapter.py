"""Uni-robot-agent integration. The only API available to the evaluated model."""

from functools import partial

from uni_robot_agent.execution.scheduler import ToolExecutionPolicy
from uni_robot_agent.integrations.base import EpisodeOutcome, IntegrationSpec
from uni_robot_agent.integrations.composition import ToolModule, assemble_tools
from uni_robot_agent.tools.toolkit import (
    ToolOutput,
    ToolProvider,
    ToolSpec,
    bind_tools,
    schema,
)

from material_bench.grade import grade

active_trial = None
HELP = {
    "observe": "查询已公开的测量记录及剩余预算。",
    "press": "按指定工况按压，返回位移和实际按压力，耗费 1 点。",
    "slide": "先按压后滑动，返回位移、按压力及稳态滑动的实际法向力与切向力，耗费 3 点。",
    "submit": "提交最终答案并封存，不能修改。",
}


class SensorTools(ToolProvider):
    provider_id = "material_bench"

    def __init__(self, session):
        self.session = session

    def invoke(self, name, **args):
        trial = self.session.episode
        try:
            return ToolOutput(obs=trial.call(name, **args))
        except Exception as exc:
            trial.fault = exc
            return ToolOutput(success=False, error="simulator_error")

    def get_tools(self):
        case = self.session.episode.case
        specs = []
        for name in ["observe", *case["modes"], "submit"]:
            fields = {
                "basis": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 300,
                    "description": "当前已知依据，一句可核对的中文事实。",
                },
                "intent": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                    "description": "本次操作的公开目的。",
                },
            }
            if name in case["modes"]:
                fields["site"] = {"type": "string", "enum": list(case["sites"])}
            if name == "submit":
                fields.update(
                    answer={"type": "string", "minLength": 1, "maxLength": 32},
                    confidence={"type": "number", "minimum": 0, "maximum": 1},
                )
            specs.append(
                ToolSpec(
                    name, HELP[name], schema(fields, fields), readonly=name == "observe"
                )
            )
        return bind_tools(
            specs,
            provider_id=self.provider_id,
            handlers={s.name: partial(self.invoke, s.name) for s in specs},
        )


class MaterialSession:
    action_model_name = None

    def __init__(self, context):
        self.context = context
        self.episode = active_trial

    def start(self):
        self.tool_assembly = assemble_tools(self, self.context.tool_modules)
        self.tool_providers = self.tool_assembly.providers

    def task_succeeded(self):
        return self.episode.result["correct"] if self.episode.result else None

    def finalize(self, *, agent_result, error):
        t = self.episode
        if error or t.fault:
            return EpisodeOutcome(
                success=None, accepted=False, failure_category="interrupted"
            )
        t.result = grade(t.case, t.ref, t.steps)
        return EpisodeOutcome(success=self.task_succeeded())

    def close(self):
        pass


def get_integration_spec():
    policies = {
        n: ToolExecutionPolicy(
            concurrency="exclusive",
            mutates_world=n != "observe",
            ends_episode=n == "submit",
        )
        for n in HELP
    }
    return IntegrationSpec(
        name="adapter",
        create_session=MaterialSession,
        tool_profiles={"direct": (ToolModule("touch", SensorTools, policies),)},
        requires_env_url=False,
        allow_automatic_retry=False,
    )
