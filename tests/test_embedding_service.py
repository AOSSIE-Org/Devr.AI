import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from tests._helpers import setup_test_environment

setup_test_environment()

from app.models.database.weaviate import WeaviateUserProfile  # noqa: E402
from app.services.embedding_service.service import EmbeddingService  # noqa: E402


class _FakeTensor:
    def __init__(self, data):
        self._data = data

    def __getitem__(self, idx):
        return _FakeTensor(self._data[idx])

    def cpu(self):
        return self

    def tolist(self):
        return self._data


class TestEmbeddingService(unittest.IsolatedAsyncioTestCase):
    """Offline CPU unit tests for EmbeddingService using mocked model and LLM."""

    def setUp(self):
        self.service = EmbeddingService(device="cpu")
        self.mock_model = MagicMock()
        self.mock_model.get_sentence_embedding_dimension.return_value = 384

    def test_default_device_is_cpu(self):
        self.assertEqual(self.service.device, "cpu")
        self.assertIsNone(self.service._model)
        self.assertIsNone(self.service._llm)

    async def test_get_embedding_returns_vector_list(self):
        expected_vector = [0.25] * 384
        self.mock_model.encode.return_value = _FakeTensor([expected_vector])
        self.service._model = self.mock_model

        embedding = await self.service.get_embedding("Hi, this seems to be great!")

        self.assertEqual(len(embedding), 384)
        self.assertEqual(embedding, expected_vector)
        self.mock_model.encode.assert_called_once()

    async def test_get_embeddings_batch_returns_list_of_vectors(self):
        expected_vectors = [[0.1] * 384, [0.2] * 384]
        self.mock_model.encode.return_value = _FakeTensor(expected_vectors)
        self.service._model = self.mock_model

        embeddings = await self.service.get_embeddings(["First text", "Second text"])

        self.assertEqual(len(embeddings), 2)
        self.assertEqual(len(embeddings[0]), 384)
        self.assertEqual(embeddings, expected_vectors)

    def test_get_model_info_and_clear_cache(self):
        self.service._model = self.mock_model
        info = self.service.get_model_info()

        self.assertEqual(info["model_name"], self.service.model_name)
        self.assertEqual(info["device"], "cpu")
        self.assertEqual(info["embedding_size"], 384)

        with patch("app.services.embedding_service.service.torch.cuda.is_available", return_value=False):
            self.service.clear_cache()

        self.assertIsNone(self.service._model)
        self.assertIsNone(self.service._llm)

    async def test_process_user_profile_updates_profile_text_and_returns_embedding(self):
        expected_vector = [0.5] * 384
        self.mock_model.encode.return_value = _FakeTensor([expected_vector])
        self.service._model = self.mock_model

        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content="Experienced Python contributor."))
        self.service._llm = mock_llm

        profile = WeaviateUserProfile(
            user_id=str(uuid4()),
            github_username="alice-dev",
            bio="Python maintainer",
            languages=["Python"],
            topics=["backend"],
            profile_text_for_embedding="",
        )

        updated_profile, embedding = await self.service.process_user_profile(profile)

        self.assertEqual(updated_profile.profile_text_for_embedding, "Experienced Python contributor.")
        self.assertEqual(embedding, expected_vector)
        mock_llm.ainvoke.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
