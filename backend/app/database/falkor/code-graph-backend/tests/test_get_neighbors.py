import unittest
from unittest.mock import patch

from api.index import app


class TestGetNeighbors(unittest.TestCase):
    @patch("api.index.SECRET_TOKEN", "test-token")
    @patch("api.index.graph_exists", return_value=True)
    @patch("api.index.Graph", side_effect=Exception("db down"))
    def test_database_error_returns_json_500(self, _graph, _exists):
        response = app.test_client().post(
            "/get_neighbors",
            json={"repo": "demo", "node_ids": [1]},
            headers={"Authorization": "test-token"},
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json(), {"status": "Internal server error"})


if __name__ == "__main__":
    unittest.main()