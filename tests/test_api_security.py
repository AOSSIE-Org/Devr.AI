import os
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = str(REPO_ROOT / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "test-supabase-key")

from fastapi import HTTPException  # noqa: E402
from app.api.v1 import auth, health, integrations  # noqa: E402
from app.models.integration import IntegrationCreateRequest, IntegrationUpdateRequest  # noqa: E402


class TestOAuthHtmlEscaping(unittest.TestCase):
    """Ensure OAuth HTML responses escape dynamic values to prevent XSS."""

    def test_success_response_escapes_html_payload(self):
        payload = '<script>alert("xss")</script>'
        rendered = auth._success_response(payload)

        self.assertNotIn(payload, rendered)
        self.assertIn("&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;", rendered)

    def test_error_response_escapes_html_payload(self):
        payload = '<img src=x onerror="alert(1)">'
        rendered = auth._error_response(payload)

        self.assertNotIn(payload, rendered)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", rendered)


class TestApiErrorSanitization(unittest.IsolatedAsyncioTestCase):
    """Ensure unexpected exceptions are not leaked in HTTP 500/503 responses."""

    async def test_auth_callback_already_linked_does_not_leak_exception(self):
        mock_supabase = MagicMock()
        mock_supabase.auth.exchange_code_for_session = AsyncMock(
            return_value=MagicMock(
                user=MagicMock(
                    id="user-1",
                    email="user@example.com",
                    user_metadata={"provider_id": "123", "user_name": '<svg onload="alert(1)">'},
                )
            )
        )

        with (
            patch.object(auth, "get_verification_session_info", AsyncMock(return_value={"discord_id": "1"})),
            patch.object(auth, "get_supabase_client", return_value=mock_supabase),
            patch.object(
                auth,
                "find_user_by_session_and_verify",
                AsyncMock(side_effect=Exception("DB constraint detail: already linked secret_row")),
            ),
        ):
            rendered = await auth.auth_callback(
                request=MagicMock(),
                code="code-1",
                session="sess-1",
                app_instance=MagicMock(),
            )

        self.assertNotIn("secret_row", rendered)
        self.assertNotIn("<svg", rendered)
        self.assertIn("already linked", rendered)

    async def test_integrations_routes_sanitize_500_and_preserve_404(self):
        user_id = uuid4()
        integration_id = uuid4()
        secret_error = RuntimeError("postgres://user:secret_pw@db.internal:5432")

        with patch.object(integrations, "integration_service") as mock_service:
            mock_service.create_integration = AsyncMock(side_effect=secret_error)
            with self.assertRaises(HTTPException) as ctx:
                await integrations.create_integration(
                    IntegrationCreateRequest(platform="github", organization_name="AOSSIE-Org"),
                    user_id=user_id,
                )
            self.assertEqual(ctx.exception.status_code, 500)
            self.assertEqual(ctx.exception.detail, "Failed to create integration")

            mock_service.get_integrations = AsyncMock(side_effect=secret_error)
            with self.assertRaises(HTTPException) as ctx:
                await integrations.list_integrations(user_id=user_id)
            self.assertEqual(ctx.exception.status_code, 500)
            self.assertEqual(ctx.exception.detail, "Failed to list integrations")

            mock_service.get_integration_status = AsyncMock(side_effect=secret_error)
            with self.assertRaises(HTTPException) as ctx:
                await integrations.get_integration_status("github", user_id=user_id)
            self.assertEqual(ctx.exception.status_code, 500)
            self.assertEqual(ctx.exception.detail, "Failed to retrieve integration status")

            mock_service.get_integration = AsyncMock(return_value=None)
            with self.assertRaises(HTTPException) as ctx:
                await integrations.get_integration(integration_id, user_id=user_id)
            self.assertEqual(ctx.exception.status_code, 404)
            self.assertEqual(ctx.exception.detail, "Integration not found")

            mock_service.get_integration = AsyncMock(side_effect=secret_error)
            with self.assertRaises(HTTPException) as ctx:
                await integrations.get_integration(integration_id, user_id=user_id)
            self.assertEqual(ctx.exception.status_code, 500)
            self.assertEqual(ctx.exception.detail, "Failed to retrieve integration")

            mock_service.update_integration = AsyncMock(side_effect=secret_error)
            with self.assertRaises(HTTPException) as ctx:
                await integrations.update_integration(
                    integration_id,
                    IntegrationUpdateRequest(organization_name="AOSSIE-Org"),
                    user_id=user_id,
                )
            self.assertEqual(ctx.exception.status_code, 500)
            self.assertEqual(ctx.exception.detail, "Failed to update integration")

            mock_service.delete_integration = AsyncMock(side_effect=secret_error)
            with self.assertRaises(HTTPException) as ctx:
                await integrations.delete_integration(integration_id, user_id=user_id)
            self.assertEqual(ctx.exception.status_code, 500)
            self.assertEqual(ctx.exception.detail, "Failed to delete integration")

    async def test_health_routes_sanitize_503_errors(self):
        secret_error = RuntimeError("internal host 10.0.0.42 unreachable")

        with patch.object(health, "get_weaviate_client", side_effect=secret_error):
            with self.assertRaises(HTTPException) as ctx:
                await health.health_check(app_instance=MagicMock())
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertEqual(
                ctx.exception.detail,
                {"status": "unhealthy", "error": "Service health check failed"},
            )

            with self.assertRaises(HTTPException) as ctx:
                await health.weaviate_health()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertEqual(
                ctx.exception.detail,
                {"service": "weaviate", "status": "unhealthy", "error": "Weaviate service unavailable"},
            )

        broken_app = MagicMock()
        broken_bot = MagicMock()
        broken_bot.is_closed.side_effect = secret_error
        broken_app.discord_bot = broken_bot
        with self.assertRaises(HTTPException) as ctx:
            await health.discord_health(app_instance=broken_app)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(
            ctx.exception.detail,
            {"service": "discord_bot", "status": "unhealthy", "error": "Discord bot health check failed"},
        )


if __name__ == "__main__":
    unittest.main()
