"""Single-session uni-robot-agent integration, loaded only inside the host process."""

from functools import partial

from uni_robot_agent.execution.scheduler import ToolExecutionPolicy
from uni_robot_agent.integrations.base import EpisodeOutcome, IntegrationSpec
from uni_robot_agent.integrations.composition import ToolModule
from uni_robot_agent.tools.toolkit import ToolOutput, ToolProvider, ToolSpec, bind_tools

from material_bench.adapter import MaterialSession

# The host binds one local instance before Session starts, and clears it on exit.
active = None


class PublicTools(ToolProvider):
    provider_id = "materials_v3"

    def __init__(self, session):
        self.session = session

    def invoke(self, name, **arguments):
        return ToolOutput(obs=self.session.episode.step(name, arguments))

    def get_tools(self):
        specs = [
            ToolSpec(
                name,
                spec["description"],
                spec["input_schema"],
                readonly=name == "observe",
            )
            for name, spec in self.session.episode.tools.items()
        ]
        return bind_tools(
            specs,
            provider_id=self.provider_id,
            handlers={s.name: partial(self.invoke, s.name) for s in specs},
        )


class LocalSession(MaterialSession):
    def __init__(self, context):
        if active is None:
            raise RuntimeError("Use a fresh materials_v3.host process")
        self.context = context
        self.episode = active

    def task_succeeded(self):
        return self.episode.success

    def finalize(self, *, agent_result, error):
        if error or not self.episode.closed:
            return EpisodeOutcome(
                success=None, accepted=False, failure_category="interrupted"
            )
        self.episode.finalize()
        return EpisodeOutcome(success=self.task_succeeded())


def get_integration_spec():
    policies = {
        name: ToolExecutionPolicy(
            concurrency="exclusive",
            mutates_world=name != "observe",
            ends_episode=name == "submit",
        )
        for name in ("prior", "observe", "probe", "drive", "submit")
    }
    return IntegrationSpec(
        name="v3_adapter",
        create_session=LocalSession,
        tool_profiles={"direct": (ToolModule("touch", PublicTools, policies),)},
        requires_env_url=False,
        allow_automatic_retry=False,
    )
