import sys
import importlib.util
from pathlib import Path
from types import ModuleType

# Load AgentState without executing app.agents/__init__.py
state_path = Path(__file__).resolve().parents[2] / "agents" / "state.py"
spec = importlib.util.spec_from_file_location(
    "app.agents.state",
    state_path
)
state_module = importlib.util.module_from_spec(spec)
sys.modules["app.agents.state"] = state_module
spec.loader.exec_module(state_module)

# Prevent app.agents/__init__.py from importing the full agent stack
agents_package = ModuleType("app.agents")
agents_package.__path__ = [
    str(state_path.parent)
]

sys.modules["app.agents"] = agents_package
