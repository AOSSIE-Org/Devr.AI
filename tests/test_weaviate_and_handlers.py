import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = str(REPO_ROOT / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.events.base import BaseEvent  # noqa: E402
from app.core.events.enums import EventType, PlatformType  # noqa: E402
from app.core.handler.message_handler import MessageHandler  # noqa: E402
from app.database.weaviate import client as weaviate_client_module  # noqa: E402
from app.database.weaviate.operations import WeaviateUserOperations  # noqa: E402


class TestWeaviateClientAndOperations(unittest.IsolatedAsyncioTestCase):
    """Verify Weaviate client concurrency isolation and exact-match distance handling."""

    async def test_concurrent_get_weaviate_client_does_not_close_sibling(self):
        clients = []

        def _make_client():
            mock_client = MagicMock()
            mock_client.is_closed = False

            async def _connect():
                mock_client.is_closed = False

            async def _close():
                mock_client.is_closed = True

            mock_client.connect = AsyncMock(side_effect=_connect)
            mock_client.close = AsyncMock(side_effect=_close)
            clients.append(mock_client)
            return mock_client

        first_entered = asyncio.Event()
        second_closed = asyncio.Event()

        async def _first_caller():
            async with weaviate_client_module.get_weaviate_client() as client_one:
                first_entered.set()
                await second_closed.wait()
                self.assertFalse(client_one.is_closed)

        async def _second_caller():
            await first_entered.wait()
            async with weaviate_client_module.get_weaviate_client() as client_two:
                self.assertFalse(client_two.is_closed)
            second_closed.set()

        with patch.object(weaviate_client_module.weaviate, "use_async_with_local", side_effect=_make_client):
            await asyncio.gather(_first_caller(), _second_caller())

        self.assertEqual(len(clients), 2)
        self.assertIsNot(clients[0], clients[1])
        self.assertTrue(clients[0].is_closed)
        self.assertTrue(clients[1].is_closed)

    async def test_exact_match_distance_zero_preserves_similarity_one(self):
        mock_obj = MagicMock(
            properties={
                "user_id": "user-1",
                "github_username": "exact-match",
                "display_name": "Exact Match",
                "bio": "Maintainer",
                "languages": ["Python"],
                "topics": ["ai"],
                "followers_count": 10,
                "total_stars_received": 25,
                "profile_text_for_embedding": "summary",
            },
            metadata=MagicMock(distance=0.0),
        )
        mock_collection = MagicMock()
        mock_collection.query.near_vector = AsyncMock(return_value=MagicMock(objects=[mock_obj]))
        mock_client = MagicMock()
        mock_client.collections.get.return_value = mock_collection

        @asynccontextmanager
        async def _ctx():
            yield mock_client

        ops = WeaviateUserOperations()
        with patch("app.database.weaviate.operations.get_weaviate_client", _ctx):
            results = await ops.search_similar_contributors([0.1] * 384, limit=5)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["distance"], 0.0)
        self.assertEqual(results[0]["similarity_score"], 1.0)


class TestMessageHandlerFaqRouting(unittest.IsolatedAsyncioTestCase):
    """Verify MessageHandler unpacks FAQ tuple and forwards valid BaseEvent content."""

    async def test_non_faq_message_is_not_routed_to_faq_handler(self):
        handler = MessageHandler()
        handler.faq_handler.handle = AsyncMock(return_value={"success": True, "action": "faq_response_sent"})

        event = BaseEvent(
            id="evt-1",
            platform=PlatformType.DISCORD,
            event_type=EventType.MESSAGE_CREATED,
            actor_id="user-1",
            channel_id="12345",
            raw_data={"channel_id": "12345"},
            content="Hello team, how is the build going?",
        )

        result = await handler.handle(event)

        self.assertEqual(result, {"success": True, "action": "message_processed"})
        handler.faq_handler.handle.assert_not_awaited()

    async def test_faq_message_routes_with_populated_content(self):
        handler = MessageHandler()
        handler.faq_handler.handle = AsyncMock(return_value={"success": True, "action": "faq_response_sent"})

        event = BaseEvent(
            id="evt-2",
            platform=PlatformType.DISCORD,
            event_type=EventType.MESSAGE_CREATED,
            actor_id="user-2",
            channel_id="67890",
            raw_data={},
            content="  What is Devr.AI?  ",
        )

        result = await handler.handle(event)

        self.assertEqual(result, {"success": True, "action": "faq_response_sent"})
        handler.faq_handler.handle.assert_awaited_once()
        forwarded_event = handler.faq_handler.handle.await_args.args[0]
        self.assertEqual(forwarded_event.event_type, EventType.FAQ_REQUESTED)
        self.assertEqual(forwarded_event.content, "what is devr.ai?")
        self.assertEqual(forwarded_event.channel_id, "67890")


if __name__ == "__main__":
    unittest.main()
