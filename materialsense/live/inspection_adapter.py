"""uni-robot-agent integration. Tools cannot choose a path, inspect layouts, or reset."""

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

from live.match import HELP, SLOTS, verify, write_json

active_trial = None


class InspectionTools(ToolProvider):
    provider_id = "material_inspection"

    def __init__(self, session):
        self.session = session

    def invoke(self, name, **args):
        try:
            return ToolOutput(obs=self.session.episode.call(name, **args))
        except Exception as exc:  # noqa: BLE001 - keep simulator failures outside the policy
            self.session.episode.fault = exc
            return ToolOutput(success=False, error="motion_error")

    def get_tools(self):
        specs = []
        for name, description in HELP.items():
            fields = (
                {}
                if name == "observe"
                else {
                    "sample": {
                        "type": "string",
                        "enum": [*SLOTS[1:], "NONE"]
                        if name == "submit"
                        else list(SLOTS),
                    },
                    "intent": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 100,
                        "description": "公开展示的简短中文操作目的或提交依据，建议 20 至 45 字。",
                    },
                }
            )
            specs.append(
                ToolSpec(
                    name,
                    description,
                    schema(fields, fields),
                    readonly=name == "observe",
                )
            )
        return bind_tools(
            specs,
            provider_id=self.provider_id,
            handlers={n: partial(self.invoke, n) for n in HELP},
        )


class InspectionSession:
    action_model_name = None

    def __init__(self, context):
        self.episode = active_trial
        self.context = context

    def start(self):
        assert self.episode is not None
        self.tool_assembly = assemble_tools(self, self.context.tool_modules)
        self.tool_providers = self.tool_assembly.providers

    def task_succeeded(self):
        return self.episode.result["correct"] if self.episode.result else None

    def finalize(self, *, agent_result, error):
        trial = self.episode
        if error or not trial.submission or getattr(trial, "fault", None):
            return EpisodeOutcome(
                success=None, accepted=False, failure_category="interrupted"
            )
        audit = verify(trial.layout)
        submit = trial.submission["sample"]
        trial.result = {
            "submitted": submit,
            "correct": audit["correct_answer"] == submit,
            "spent": trial.submission["spent"],
            "actions": len(trial.ledger),
            **audit,
        }
        write_json(trial.path / "grade.json", trial.result)
        return EpisodeOutcome(success=self.task_succeeded())

    def close(self):
        pass


def get_integration_spec():
    policies = {
        name: ToolExecutionPolicy(
            concurrency="exclusive",
            mutates_world=name != "observe",
            ends_episode=name == "submit",
        )
        for name in HELP
    }
    return IntegrationSpec(
        name="inspection_adapter",
        create_session=InspectionSession,
        tool_profiles={"direct": (ToolModule("touch", InspectionTools, policies),)},
        requires_env_url=False,
        allow_automatic_retry=False,
    )
