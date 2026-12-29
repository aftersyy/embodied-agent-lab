"""Expose calibrated tools only. All episodes run through the RUA scheduler."""

from functools import partial

from uni_robot_agent.execution.scheduler import ToolExecutionPolicy
from uni_robot_agent.integrations.base import EpisodeOutcome, IntegrationSpec
from uni_robot_agent.integrations.composition import ToolModule
from uni_robot_agent.tools.toolkit import ToolSpec, bind_tools, schema

from material_bench.adapter import HELP, MaterialSession, SensorTools

active_trial = None


class LayerTools(SensorTools):
    def get_tools(self):
        t = self.session.episode
        actions = t.impl.tools(t.case)
        actions.update(
            observe=(HELP["observe"], {}),
            submit=(
                HELP["submit"],
                {
                    "answer": {"type": "string", "minLength": 1, "maxLength": 32},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            ),
        )
        specs = []
        for name, (helptext, params) in actions.items():
            fields = {
                "basis": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 300,
                    "description": "已知的可核实读数或现象，中文一句话。",
                },
                "intent": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                    "description": "公开的操作目的，中文一句话。",
                },
                **params,
            }
            specs.append(
                ToolSpec(
                    name, helptext, schema(fields, fields), readonly=name == "observe"
                )
            )
        return bind_tools(
            specs,
            provider_id=self.provider_id,
            handlers={s.name: partial(self.invoke, s.name) for s in specs},
        )


class LayerSession(MaterialSession):
    def __init__(self, context):
        self.context = context
        self.episode = active_trial

    def finalize(self, *, agent_result, error):
        t = self.episode
        if error or t.fault:
            return EpisodeOutcome(
                success=None, accepted=False, failure_category="interrupted"
            )
        t.result = t.impl.assess(t.case, t.ref, t.steps)
        return EpisodeOutcome(success=t.result["correct"])


def get_integration_spec():
    policies = {
        name: ToolExecutionPolicy(
            concurrency="exclusive",
            mutates_world=name != "observe",
            ends_episode=name == "submit",
        )
        for name in [*HELP, "drive"]
    }
    return IntegrationSpec(
        name="layer_adapter",
        create_session=LayerSession,
        tool_profiles={"direct": (ToolModule("touch", LayerTools, policies),)},
        requires_env_url=False,
        allow_automatic_retry=False,
    )
