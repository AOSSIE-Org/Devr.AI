import os
import sys
from pathlib import Path


def setup_test_environment() -> None:
    """Ensure backend is on sys.path and required test env defaults exist."""
    repo_root = Path(__file__).resolve().parent.parent
    backend_dir = str(repo_root / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)

    os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
    os.environ.setdefault("SUPABASE_KEY", "test-supabase-key")
