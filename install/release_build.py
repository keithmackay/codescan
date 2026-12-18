"""Build an unpublished development payload and pinned launcher prototypes.

Run from an installed development checkout; this never signs or publishes a release.
"""

import argparse
import json
from pathlib import Path

from codespyglass.release import ReleaseError
from codespyglass.release_artifacts import build_development_bundle
from codespyglass.release_launchers import write_development_launchers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--source-revision", required=True)
    args = parser.parse_args()
    try:
        build = build_development_bundle(
            args.source,
            args.output,
            release_id=args.release_id,
            source_revision=args.source_revision,
        )
        launchers = write_development_launchers(
            Path(build["manifest"]), args.source / "install/uv-pins.tsv", args.output
        )
    except (ReleaseError, OSError):
        print("Development release build failed; output was not published.")
        return 1
    print(json.dumps({"build": build, "launchers": launchers}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
