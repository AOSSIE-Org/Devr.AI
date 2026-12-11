from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from tests._helpers import setup_test_environment

setup_test_environment()

from app.database.supabase import services as supabase_services  # noqa: E402
from app.models.database.supabase import (  # noqa: E402
    ConversationContext,
    IndexedRepository,
    Interaction,
    OrganizationIntegration,
    Repository,
    User,
)


def _make_query_builder(execute_return=None):
    builder = MagicMock()
    for method_name in ("select", "insert", "update", "delete", "eq", "limit"):
        getattr(builder, method_name).return_value = builder
    builder.execute = AsyncMock(return_value=execute_return)
    return builder


class TestSupabaseModels(unittest.TestCase):
    """Validate Pydantic schemas for Supabase tables."""

    def test_user_model_validation(self):
        now = datetime.now(timezone.utc)
        user = User(
            id=uuid4(),
            created_at=now,
            updated_at=now,
            discord_id="1234567890",
            github_username="octocat",
            display_name="Octocat",
            is_verified=True,
            skills={"python": 5, "go": 3},
            preferred_languages=["Python", "Go"],
        )
        self.assertEqual(user.display_name, "Octocat")
        self.assertEqual(user.skills["python"], 5)

    def test_repository_and_indexed_repository_models(self):
        now = datetime.now(timezone.utc)
        repo = Repository(
            id=uuid4(),
            created_at=now,
            updated_at=now,
            github_id=123456,
            full_name="AOSSIE-Org/Devr.AI",
            name="Devr.AI",
            owner="AOSSIE-Org",
            languages_used=["Python", "TypeScript"],
            is_indexed=True,
            indexing_status="completed",
        )
        indexed = IndexedRepository(
            id=uuid4(),
            created_at=now,
            updated_at=now,
            repository_full_name="AOSSIE-Org/Devr.AI",
            graph_name="Devr.AI",
            indexing_status="completed",
            indexed_by_discord_id="1234567890",
        )
        self.assertEqual(repo.full_name, "AOSSIE-Org/Devr.AI")
        self.assertFalse(indexed.is_deleted)

    def test_interaction_context_and_integration_models(self):
        now = datetime.now(timezone.utc)
        user_id = uuid4()
        interaction = Interaction(
            id=uuid4(),
            created_at=now,
            user_id=user_id,
            platform="discord",
            platform_specific_id="msg-1",
            content="How do I contribute?",
        )
        context = ConversationContext(
            id=uuid4(),
            user_id=user_id,
            platform="discord",
            memory_thread_id="thread-1",
            conversation_summary="Discussed contribution setup.",
            total_interactions=3,
            session_start_time=now,
        )
        integration = OrganizationIntegration(
            id=uuid4(),
            user_id=user_id,
            platform="github",
            organization_name="AOSSIE-Org",
            created_at=now,
            updated_at=now,
        )
        self.assertEqual(interaction.platform, "discord")
        self.assertEqual(context.total_interactions, 3)
        self.assertTrue(integration.is_active)


class TestSupabaseServices(unittest.IsolatedAsyncioTestCase):
    """Unit tests for Supabase service helpers with mocked AsyncClient."""

    async def test_ensure_user_exists_returns_existing_user_uuid(self):
        existing_uuid = str(uuid4())
        select_builder = _make_query_builder(MagicMock(data=[{"id": existing_uuid}]))
        update_builder = _make_query_builder(MagicMock(data=[{"id": existing_uuid}]))

        mock_supabase = MagicMock()
        mock_supabase.table.side_effect = [select_builder, update_builder]

        with patch.object(supabase_services, "supabase", mock_supabase):
            result = await supabase_services.ensure_user_exists(
                user_id="12345",
                platform="discord",
                username="tester",
            )

        self.assertEqual(result, existing_uuid)
        self.assertEqual(mock_supabase.table.call_count, 2)

    async def test_ensure_user_exists_creates_new_user_when_missing(self):
        new_uuid = str(uuid4())
        select_builder = _make_query_builder(MagicMock(data=[]))
        insert_builder = _make_query_builder(MagicMock(data=[{"id": new_uuid}]))

        mock_supabase = MagicMock()
        mock_supabase.table.side_effect = [select_builder, insert_builder]

        with patch.object(supabase_services, "supabase", mock_supabase):
            result = await supabase_services.ensure_user_exists(
                user_id="99999",
                platform="discord",
                username="new_user",
            )

        self.assertEqual(result, new_uuid)
        insert_builder.insert.assert_called_once()

    async def test_store_interaction_inserts_and_increments_counter(self):
        insert_builder = _make_query_builder(MagicMock(data=[{"id": str(uuid4())}]))
        rpc_builder = MagicMock()
        rpc_builder.execute = AsyncMock(return_value=MagicMock(data=1))

        mock_supabase = MagicMock()
        mock_supabase.table.return_value = insert_builder
        mock_supabase.rpc.return_value = rpc_builder

        with patch.object(supabase_services, "supabase", mock_supabase):
            stored = await supabase_services.store_interaction(
                user_uuid=str(uuid4()),
                platform="discord",
                platform_specific_id="msg-42",
                content="Hello Devr.AI",
            )

        self.assertTrue(stored)
        mock_supabase.rpc.assert_called_once()


if __name__ == "__main__":
    unittest.main()
