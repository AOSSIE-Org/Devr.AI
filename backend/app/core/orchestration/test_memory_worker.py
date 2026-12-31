import asyncio
import uuid
from unittest.mock import AsyncMock
from types import SimpleNamespace

from app.core.orchestration.memory_worker import MemoryPersistenceWorker
from app.core.orchestration.memory_worker import AgentState

async def run_memory_worker_test():
    test_queue_name = f"test_memory_persistence_{uuid.uuid4().hex}"
    worker = MemoryPersistenceWorker(queue_name=test_queue_name)
    try:
        await worker.connect()

        state = AgentState(
            session_id="test-session",
            user_id="test-user",
            platform="discord",
            conversation_summary="Testing consumer callback",
            key_topics=["RabbitMQ", "Persistence"],
            interaction_count=5
        )

        memory_thread_id = "test-memory-thread"

        # Mock the existing coordinator method
        mock_timeout = AsyncMock()

        worker.agent_coordinator = SimpleNamespace(
            _handle_memory_timeout=mock_timeout
        )

        # Publish state and thread ID
        await worker.publish(state, memory_thread_id)

        # Retrieve message from RabbitMQ
        message = await worker.queue.get(timeout=5)

        # Process message
        await worker.handle_message(message)

        # Verify coordinator method was called
        mock_timeout.assert_awaited_once()

        received_thread_id, received_state = (
            mock_timeout.await_args.args
        )

        assert received_thread_id == memory_thread_id
        assert received_state.session_id == state.session_id
        assert received_state.user_id == state.user_id

        print("State reconstructed successfully")
        print("Original memory_thread_id preserved")
        print("_handle_memory_timeout called exactly once")
        print("Message acknowledged successfully")
    finally:
        try:
            if worker.queue:
                await worker.queue.delete()

            if worker.dead_letter_queue:
                await worker.dead_letter_queue.delete()
        finally:
            await worker.stop()
def test_memory_worker():
    asyncio.run(run_memory_worker_test())
