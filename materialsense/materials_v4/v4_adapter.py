"""V4 integration, one active local environment in each fresh host process."""

from uni_robot_agent.execution.scheduler import ToolExecutionPolicy
from uni_robot_agent.integrations.base import IntegrationSpec
from uni_robot_agent.integrations.composition import ToolModule

from materials_v3.v3_adapter import LocalSession, PublicTools

active = None


class V4Tools(PublicTools):
    provider_id = "materials_v4"


class V4Session(LocalSession):
    def __init__(self, context):
        if active is None:
            raise RuntimeError("Start materials_v4.host first")
        self.context = context
        self.episode = active


def get_integration_spec():
    policies = {
        name: ToolExecutionPolicy(
            concurrency="exclusive", mutates_world=True, ends_episode=name == "submit"
        )
        for name in (active.tools if active else ("probe", "submit", "advance"))
    }
    return IntegrationSpec(
        name="v4_adapter",
        create_session=V4Session,
        tool_profiles={"direct": (ToolModule("v4", V4Tools, policies),)},
        requires_env_url=False,
        allow_automatic_retry=False,
    )
