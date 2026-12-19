"""What role a source file plays, judged from its path alone.

Shared by the module graph (which edges close a production cycle) and the dependency
usage view (which importing files are test or build tooling). Only the relative path is
read; nothing is opened.
"""

from __future__ import annotations

import re

from codespyglass.insights.delivery import _TEST_PATH

PRODUCTION = "production"
TEST = "test"
BUILD_CONFIG = "build-config"
TOOLING = "tooling"
ROLES = (PRODUCTION, TEST, BUILD_CONFIG, TOOLING)

_TOOLING_CONFIG = re.compile(
    r"(^|/)(?:"
    r"(?:vitest|jest|playwright|cypress|webpack|vite|rollup|eslint|babel|tailwind|postcss|tsup"
    r"|next|nuxt|svelte|astro|remix|esbuild|prettier|stylelint|metro|storybook|turbo)"
    r"\.config(?:\.[^/.]+)+"
    r"|karma\.conf(?:\.[^/.]+)+"
    r"|\.eslintrc(?:\.[^/]+)?"
    r"|conftest\.py|noxfile\.py|setup\.py|build\.rs"
    r"|Gruntfile(?:\.[^/.]+)+|gulpfile(?:\.[^/.]+)+"
    r")$",
    re.IGNORECASE,
)
# Build and maintenance scripts: anything under a `scripts/` or `tools/` folder, at any depth.
_TOOLING_DIR = re.compile(r"(^|/)(?:scripts|tools)/", re.IGNORECASE)


def is_tooling_config(path: str) -> bool:
    """Well-known test/build tool configuration; labels an importing file, nothing else."""
    return bool(_TOOLING_CONFIG.search(path))


def is_tooling_path(path: str) -> bool:
    """A file inside a `scripts/` or `tools/` folder."""
    return bool(_TOOLING_DIR.search(path))


def source_role(path: str) -> str:
    """`production`, `test`, `build-config` or `tooling` for one relative path."""
    if _TEST_PATH.search(path):
        return TEST
    if is_tooling_config(path):
        return BUILD_CONFIG
    if is_tooling_path(path):
        return TOOLING
    return PRODUCTION
