"""Purple Arena — an agentic red-vs-blue cyber range."""

from pathlib import Path

__version__ = "0.0.1"

# The installed project's root (the repo dir, via the editable install). Used to
# find config/ and lab/ so the `arena` command works from any directory.
PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent


def resolve_project_path(relname: str) -> str:
    """Resolve a project-relative path: prefer the current directory (so running
    from inside the repo still works and picks up local edits), else fall back to
    the installed project root."""
    here = Path(relname)
    if here.exists():
        return str(here)
    return str(PROJECT_ROOT / relname)
