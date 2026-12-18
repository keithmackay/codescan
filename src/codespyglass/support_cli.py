"""Preview and explicitly export allowlisted local diagnostics from a saved run.

This entry point never uploads, resumes analysis or copies arbitrary run files.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NoReturn, cast

from codespyglass import __version__
from codespyglass.assessment_models import StageResult
from codespyglass.assessment_sessions import AssessmentSession, StageEvent, load_session
from codespyglass.support_bundle import build_support_bundle, write_support_bundle

Input = Callable[[str], str]
Output = Callable[[str], object]


class _SupportParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.exit(
            2,
            "codespyglass support: Invalid command or arguments. Use preview RUN_ID, or export RUN_ID --output ABS_DIR [--yes].\n",
        )


def _run_id(value: str) -> str:
    try:
        if str(uuid.UUID(value)) == value:
            return value
    except (ValueError, TypeError, AttributeError):
        pass
    raise argparse.ArgumentTypeError("Choose a canonical saved assessment run identifier.")


def _output_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or not path.name or not value.isprintable():
        raise argparse.ArgumentTypeError("Choose a new absolute support directory.")
    return path


def _add_operations(parser: argparse.ArgumentParser) -> None:
    operations = parser.add_subparsers(
        dest="support_command", required=True, parser_class=_SupportParser
    )
    preview = operations.add_parser(
        "preview", help="show exact outgoing diagnostics without creating a package"
    )
    preview.add_argument("run_id", metavar="RUN_ID", type=_run_id)
    export = operations.add_parser(
        "export", help="preview and create a local support package; never sends it"
    )
    export.add_argument("run_id", metavar="RUN_ID", type=_run_id)
    export.add_argument(
        "--output",
        metavar="ABS_DIR",
        type=_output_path,
        required=True,
        help="new support folder under an existing private parent, outside assessed projects",
    )
    export.add_argument(
        "--yes",
        action="store_true",
        help="explicitly authorize local package creation without a prompt",
    )


def add_support_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
) -> argparse.ArgumentParser:
    """Register beneath the shared CLI; dispatch support namespaces with run_support."""
    parser = commands.add_parser("support", help="preview and export private local diagnostics")
    _add_operations(parser)
    return parser


def latest_stage_results(session: AssessmentSession) -> tuple[StageResult, ...]:
    """Use the latest recorded snapshot for each stage, including its latest attempt."""
    latest: dict[str, StageEvent] = {}
    for event in session.events:
        latest[event.stage_id] = event
    return tuple(
        StageResult(
            event.stage_id,
            event.state,
            event.started_at,
            event.recorded_at,
            event.attempt,
            event.error_code,
            event.artifact,
            event.artifact_sha256,
            event.input_sha256,
        )
        for event in latest.values()
    )


def _valid_export_destination(output: Path, targets: tuple[Path, ...]) -> bool:
    try:
        return (
            output.is_absolute()
            and bool(output.name)
            and ".." not in output.parts
            and not output.exists()
            and not output.is_symlink()
            and output.parent.is_dir()
            and not any(output.resolve().is_relative_to(target.resolve()) for target in targets)
        )
    except (OSError, RuntimeError):
        return False


def run_support(
    args: argparse.Namespace,
    *,
    input_fn: Input | None = None,
    output_fn: Output | None = None,
    error_fn: Output | None = None,
    interactive: bool | None = None,
) -> int:
    """Return 0 success/decline, 1 operation failure, 2 usage/consent error, 130 interrupt."""
    tell = output_fn or print
    error = error_fn or (lambda text: print(text, file=sys.stderr))
    action = getattr(args, "support_command", None)
    identifier = getattr(args, "run_id", None)
    output = getattr(args, "output", None)
    yes = getattr(args, "yes", False)
    try:
        if action not in {"preview", "export"} or not isinstance(identifier, str):
            raise ValueError
        _run_id(identifier)
        if type(yes) is not bool:
            raise ValueError
        if action == "export" and (
            not isinstance(output, Path) or _output_path(str(output)) != output
        ):
            raise ValueError
    except (ValueError, argparse.ArgumentTypeError, TypeError):
        error("codespyglass support: Choose a valid saved run and a new absolute output directory.")
        return 2
    try:
        session = load_session(identifier)
        payload = build_support_bundle(
            session.plan, latest_stage_results(session), codespyglass_version=__version__
        )
        targets = (session.plan.root,) if session.plan.root is not None else ()
    except KeyboardInterrupt:
        error("codespyglass support: Support preview was interrupted.")
        return 130
    except Exception:  # noqa: BLE001 - private journal/provider details never enter console diagnostics
        error("codespyglass support: The saved assessment could not be read or summarized safely.")
        return 1
    destination = cast(
        Path, output
    )  # Export arguments were validated before reading private state.
    if action == "export" and not _valid_export_destination(destination, targets):
        error(
            "codespyglass support: Choose a new absolute folder under an existing private parent outside assessed projects."
        )
        return 2
    tell(
        "Local support preview. Nothing has been uploaded or sent. Latest recorded stage attempts only."
    )
    tell(json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2))
    if action == "preview":
        return 0
    if not yes:
        try:
            terminal = (
                bool(getattr(sys.stdin, "isatty", lambda: False)())
                if interactive is None
                else interactive
            )
        except (OSError, ValueError, RuntimeError):
            terminal = False
        if not terminal:
            error(
                "codespyglass support: Local export requires interactive confirmation or explicit --yes."
            )
            return 2
        try:
            answer = (input_fn or input)(
                "Create this local support package? Nothing will be sent. [y/N]: "
            )
            if not isinstance(answer, str):
                raise TypeError
            accepted = answer.strip().casefold() in {"y", "yes"}
        except EOFError:
            tell("Local support export cancelled; no package was created.")
            return 0
        except KeyboardInterrupt:
            tell("Local support export cancelled; no package was created.")
            return 130
        except Exception:  # noqa: BLE001 - confirmation I/O cannot disclose raw terminal errors
            error("codespyglass support: Confirmation could not be read; no package was created.")
            return 2
        if not accepted:
            tell("Local support export cancelled; no package was created.")
            return 0
    try:
        write_support_bundle(payload, destination, targets=targets)
    except KeyboardInterrupt:
        error(
            "codespyglass support: Export was interrupted; inspect the chosen output folder before retrying."
        )
        return 130
    except Exception:  # noqa: BLE001 - no raw output paths, identities or exceptions in shared diagnostics
        error(
            "codespyglass support: The local package could not be saved safely. Choose a new private output folder."
        )
        return 1
    tell(
        "Local package created: support.json, support.html and support.zip. Nothing has been uploaded or sent."
    )
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn: Input | None = None,
    output_fn: Output | None = None,
    error_fn: Output | None = None,
    interactive: bool | None = None,
) -> int:
    parser = _SupportParser(
        prog="codespyglass support",
        description="Preview and explicitly create local allowlisted diagnostics; never uploads.",
    )
    _add_operations(parser)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    return run_support(
        args, input_fn=input_fn, output_fn=output_fn, error_fn=error_fn, interactive=interactive
    )


if __name__ == "__main__":
    raise SystemExit(main())
