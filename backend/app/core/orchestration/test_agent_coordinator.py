import sys
import asyncio
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

# Reuse the AgentState model loaded by the memory worker
from app.core.orchestration.memory_worker import AgentState


# --------------------------------------------------
# Isolate unavailable external integrations
# --------------------------------------------------

agents_package = ModuleType("app.agents")
agents_package.__path__ = []

state_module = ModuleType("app.agents.state")
state_module.AgentState = AgentState

devrel_package = ModuleType("app.agents.devrel")
devrel_package.__path__ = []

nodes_package = ModuleType("app.agents.devrel.nodes")
nodes_package.__path__ = []

agent_module = ModuleType("app.agents.devrel.agent")
agent_module.DevRelAgent = MagicMock()

summarization_module = ModuleType(
    "app.agents.devrel.nodes.summarization"
)
summarization_module.store_summary_to_database = AsyncMock()


mock_modules = {
    "app.agents": agents_package,
    "app.agents.state": state_module,
    "app.agents.devrel": devrel_package,
    "app.agents.devrel.nodes": nodes_package,
    "app.agents.devrel.agent": agent_module,
    "app.agents.devrel.nodes.summarization": summarization_module,
}


# Import the real coordinator while its integrations are mocked
with patch.dict(sys.modules, mock_modules):
    from app.core.orchestration.agent_coordinator import AgentCoordinator


# --------------------------------------------------
# Latency separation test
# --------------------------------------------------

async def run_coordinator_latency_test():

    # Mock queue manager
    queue_manager = SimpleNamespace(
        register_handler=MagicMock(),
        enqueue=AsyncMock()
    )

    coordinator = AgentCoordinator(queue_manager)

    # Agent returns a completed response and memory timeout
    result_state = SimpleNamespace(
        memory_timeout_reached=True,
        final_response="Test response"
    )

    coordinator.devrel_agent.run = AsyncMock(
        return_value=result_state
    )

    # Events represent background persistence
    persistence_started = asyncio.Event()
    release_persistence = asyncio.Event()

    persistence_task = None

    async def mock_publish(state, memory_thread_id):
        nonlocal persistence_task

        async def slow_persistence():
            persistence_started.set()
            await release_persistence.wait()

        # Simulate a consumer processing the published job
        persistence_task = asyncio.create_task(
            slow_persistence()
        )

        # Wait only until the background task has started
        await persistence_started.wait()

    # Mock the worker's publish operation
    coordinator.memory_worker = SimpleNamespace(
        publish=AsyncMock(side_effect=mock_publish)
    )

    # Mock platform response delivery
    coordinator._send_response_to_platform = AsyncMock()

    message_data = {
        "user_id": "test-user",
        "memory_thread_id": "test-memory-thread",
        "platform": "discord",
        "content": "Test message",
        "thread_id": "test-thread",
        "channel_id": "test-channel"
    }

    try:
        # Execute the actual coordinator method
        await coordinator._handle_devrel_request(message_data)

        # Verify the memory job was published
        coordinator.memory_worker.publish.assert_awaited_once_with(
            result_state,
            "test-memory-thread"
        )

        # Verify the platform response was sent
        coordinator._send_response_to_platform.assert_awaited_once_with(
            message_data,
            "Test response"
        )

        # Persistence must still be running
        assert not persistence_task.done()

        print("Memory job published successfully")
        print("Platform response sent successfully")
        print("Background persistence still running")
        print("Coordinator did not wait for persistence")

    finally:
        # Release the simulated background persistence task
        release_persistence.set()

        if persistence_task:
            await persistence_task

def test_coordinator_sends_response_when_memory_publish_fails():
    asyncio.run(
        _test_coordinator_sends_response_when_memory_publish_fails()
    )


async def _test_coordinator_sends_response_when_memory_publish_fails():
    # Mock queue manager
    queue_manager = SimpleNamespace(
        register_handler=MagicMock(),
        enqueue=AsyncMock()
    )

    coordinator = AgentCoordinator(queue_manager)

    # Agent returns a completed response and memory timeout
    result_state = SimpleNamespace(
        memory_timeout_reached=True,
        final_response="Test response"
    )

    coordinator.devrel_agent.run = AsyncMock(
        return_value=result_state
    )

    # Simulate RabbitMQ publishing failure
    coordinator.memory_worker = SimpleNamespace(
        publish=AsyncMock(
            side_effect=RuntimeError("RabbitMQ unavailable")
        )
    )

    # Mock platform response delivery
    coordinator._send_response_to_platform = AsyncMock()

    message_data = {
        "user_id": "test-user",
        "memory_thread_id": "test-memory-thread",
        "platform": "discord",
        "content": "Test message",
        "thread_id": "test-thread",
        "channel_id": "test-channel"
    }

    # Execute the actual coordinator method
    await coordinator._handle_devrel_request(message_data)

    # Verify memory publishing was attempted
    coordinator.memory_worker.publish.assert_awaited_once_with(
        result_state,
        "test-memory-thread"
    )

    # Verify platform response was still sent
    coordinator._send_response_to_platform.assert_awaited_once_with(
        message_data,
        "Test response"
    )
def test_coordinator_latency():
    asyncio.run(run_coordinator_latency_test())
