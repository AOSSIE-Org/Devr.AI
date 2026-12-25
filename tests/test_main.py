from pathlib import Path
import re
import tomllib
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestProjectConfiguration(unittest.TestCase):
    """Validate project dependency and test discovery configuration."""

    def test_pyproject_has_no_conflicting_discord_dependencies(self):
        pyproject_path = REPO_ROOT / "pyproject.toml"
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

        dependencies = data["project"]["dependencies"]
        dep_names = [re.split(r"[\s<>=!~@;\[]", dep.strip(), maxsplit=1)[0].lower() for dep in dependencies]

        self.assertIn("py-cord", dep_names)
        self.assertNotIn("discord-py", dep_names)

    def test_pyproject_poetry_and_pytest_config(self):
        pyproject_path = REPO_ROOT / "pyproject.toml"
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

        poetry_cfg = data.get("tool", {}).get("poetry", {})
        self.assertFalse(poetry_cfg.get("package-mode", True))
        self.assertNotIn("packages", poetry_cfg)

        pytest_cfg = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
        self.assertEqual(pytest_cfg.get("testpaths"), ["tests"])
        self.assertEqual(pytest_cfg.get("pythonpath"), ["backend"])

    def test_requirements_txt_uses_pycord_without_discord_py(self):
        requirements_path = REPO_ROOT / "backend" / "requirements.txt"
        lines = [
            line.strip().lower()
            for line in requirements_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertTrue(any(line.startswith("py-cord==") for line in lines))
        self.assertFalse(any(line.startswith("discord-py") or line.startswith("discord.py") for line in lines))

    def test_all_test_files_follow_pytest_naming(self):
        tests_dir = REPO_ROOT / "tests"
        non_matching = [path.name for path in tests_dir.glob("tests_*.py")]
        self.assertEqual(non_matching, [])


if __name__ == "__main__":
    unittest.main()
