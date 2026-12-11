from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from tests._helpers import setup_test_environment

setup_test_environment()

from app.database.weaviate.operations import WeaviateUserOperations  # noqa: E402
from app.models.database.weaviate import (  # noqa: E402
    WeaviatePullRequest,
    WeaviateRepository,
    WeaviateUserProfile,
)


def _sample_profile() -> WeaviateUserProfile:
    return WeaviateUserProfile(
        user_id=str(uuid4()),
        github_username="jane-dev",
        display_name="Jane Developer",
        bio="Open source contributor",
        location="Berlin, Germany",
        repositories=[
            WeaviateRepository(
                name="devr-ai",
                description="AI DevRel assistant",
                url="https://github.com/AOSSIE-Org/Devr.AI",
                languages=["Python", "TypeScript"],
                stars=120,
                forks=30,
            )
        ],
        pull_requests=[
            WeaviatePullRequest(
                title="Fix async auth",
                body="Await Supabase auth call",
                state="open",
                repository="AOSSIE-Org/Devr.AI",
                url="https://github.com/AOSSIE-Org/Devr.AI/pull/1",
            )
        ],
        languages=["Python", "TypeScript"],
        topics=["ai", "devrel"],
        followers_count=50,
        following_count=10,
        total_stars_received=120,
        total_forks=30,
        profile_text_for_embedding="Jane Developer Python TypeScript AI DevRel",
        last_updated=datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc),
    )


def _mock_client_context(mock_client):
    @asynccontextmanager
    async def _ctx():
        yield mock_client

    return _ctx


class TestWeaviateUserOperations(unittest.IsolatedAsyncioTestCase):
    """Unit tests for WeaviateUserOperations with mocked Weaviate client."""

    def setUp(self):
        self.ops = WeaviateUserOperations()
        self.profile = _sample_profile()
        self.embedding = [0.1] * 384

    def test_prepare_profile_data_serializes_nested_fields(self):
        prepared = self.ops._prepare_profile_data(self.profile)
        self.assertEqual(prepared["github_username"], "jane-dev")
        self.assertIsInstance(prepared["repositories"], str)
        self.assertIsInstance(prepared["pull_requests"], str)
        self.assertEqual(json.loads(prepared["repositories"])[0]["name"], "devr-ai")
        self.assertEqual(json.loads(prepared["pull_requests"])[0]["title"], "Fix async auth")
        self.assertTrue(prepared["last_updated"].startswith("2026-01-01T12:00:00"))

    async def test_find_user_by_id_returns_uuid_when_found(self):
        expected_uuid = str(uuid4())
        mock_obj = MagicMock(uuid=expected_uuid)
        mock_collection = MagicMock()
        mock_collection.query.fetch_objects = AsyncMock(return_value=MagicMock(objects=[mock_obj]))
        mock_client = MagicMock()
        mock_client.collections.get.return_value = mock_collection

        with patch("app.database.weaviate.operations.get_weaviate_client", _mock_client_context(mock_client)):
            found = await self.ops.find_user_by_id(self.profile.user_id)

        self.assertEqual(found, expected_uuid)

    async def test_find_user_by_id_returns_none_when_not_found(self):
        mock_collection = MagicMock()
        mock_collection.query.fetch_objects = AsyncMock(return_value=MagicMock(objects=[]))
        mock_client = MagicMock()
        mock_client.collections.get.return_value = mock_collection

        with patch("app.database.weaviate.operations.get_weaviate_client", _mock_client_context(mock_client)):
            found = await self.ops.find_user_by_id(self.profile.user_id)

        self.assertIsNone(found)

    async def test_upsert_user_profile_creates_when_missing(self):
        with (
            patch.object(self.ops, "find_user_by_id", AsyncMock(return_value=None)),
            patch.object(self.ops, "create_user_profile", AsyncMock(return_value=True)) as mock_create,
            patch.object(self.ops, "update_user_profile", AsyncMock(return_value=True)) as mock_update,
        ):
            result = await self.ops.upsert_user_profile(self.profile, self.embedding)

        self.assertTrue(result)
        mock_create.assert_awaited_once_with(self.profile, self.embedding)
        mock_update.assert_not_awaited()

    async def test_upsert_user_profile_updates_when_existing(self):
        existing_uuid = str(uuid4())
        with (
            patch.object(self.ops, "find_user_by_id", AsyncMock(return_value=existing_uuid)),
            patch.object(self.ops, "create_user_profile", AsyncMock(return_value=True)) as mock_create,
            patch.object(self.ops, "update_user_profile", AsyncMock(return_value=True)) as mock_update,
        ):
            result = await self.ops.upsert_user_profile(self.profile, self.embedding)

        self.assertTrue(result)
        mock_update.assert_awaited_once_with(existing_uuid, self.profile, self.embedding)
        mock_create.assert_not_awaited()

    async def test_search_similar_contributors_maps_results(self):
        mock_obj = MagicMock(
            properties={
                "user_id": self.profile.user_id,
                "github_username": "jane-dev",
                "display_name": "Jane Developer",
                "bio": "Open source contributor",
                "languages": ["Python"],
                "topics": ["ai"],
                "followers_count": 50,
                "total_stars_received": 120,
                "profile_text_for_embedding": "summary text",
            },
            metadata=MagicMock(distance=0.25),
        )
        mock_collection = MagicMock()
        mock_collection.query.near_vector = AsyncMock(return_value=MagicMock(objects=[mock_obj]))
        mock_client = MagicMock()
        mock_client.collections.get.return_value = mock_collection

        with patch("app.database.weaviate.operations.get_weaviate_client", _mock_client_context(mock_client)):
            results = await self.ops.search_similar_contributors(self.embedding, limit=5)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["github_username"], "jane-dev")
        self.assertAlmostEqual(results[0]["similarity_score"], 0.75)

    async def test_get_contributor_profile_deserializes_json_fields(self):
        prepared = self.ops._prepare_profile_data(self.profile)
        mock_collection = MagicMock()
        mock_collection.query.fetch_objects = AsyncMock(
            return_value=MagicMock(objects=[MagicMock(properties=prepared)])
        )
        mock_client = MagicMock()
        mock_client.collections.get.return_value = mock_collection

        with patch("app.database.weaviate.operations.get_weaviate_client", _mock_client_context(mock_client)):
            fetched = await self.ops.get_contributor_profile("jane-dev")

        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.github_username, "jane-dev")
        self.assertEqual(len(fetched.repositories), 1)
        self.assertEqual(fetched.repositories[0].name, "devr-ai")


if __name__ == "__main__":
    unittest.main()
