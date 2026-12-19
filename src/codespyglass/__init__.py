"""CodeSpyglass: portable software project assessment."""

import sys
from pathlib import Path

__version__ = "1.1.0"
TAGLINE = "Brings coding details into focus"
_COMMAND_NAMES = frozenset({"codespyglass", "spyglass", "codespyglass-web", "spyglass-web"})


def program_name(default: str) -> str:
    """The command name the user typed (including the short aliases), else ``default``."""
    invoked = Path(sys.argv[0]).name if sys.argv and sys.argv[0] else ""
    invoked = invoked.removesuffix(".exe")
    same_command = invoked.endswith("-web") == default.endswith("-web")
    return invoked if invoked in _COMMAND_NAMES and same_command else default
