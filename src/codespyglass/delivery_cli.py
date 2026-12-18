"""Command-line entry points for local delivery-work reviews and reports."""

from __future__ import annotations

import json
import os
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from codespyglass.delivery_evidence import DeliveryEvidenceError, parse_evidence_pack
from codespyglass.delivery_git import DeliveryHistory, collect_delivery_history
from codespyglass.delivery_report import render_delivery_report
from codespyglass.delivery_work import (
    ClassificationEvent,
    DeliveryWorkError,
    WorkCategory,
    append_classification,
    build_work_mix,
    latest_decisions,
    load_classification_overlay,
)


def _overlay(args: Any, history: DeliveryHistory) -> tuple[ClassificationEvent, ...]:
    return load_classification_overlay(
        history.repository_id,
        path=getattr(args, "overlay", None),
        target=args.path,
    )


def _root(path: Path) -> Path:
    try:
        value = path.resolve(strict=True)
        if not value.is_dir():
            raise OSError
        return value
    except (OSError, RuntimeError, ValueError):
        raise DeliveryWorkError("Choose an existing local Git worktree folder.") from None


def _write_report(
    output: Path, roots: tuple[Path, ...], report: dict[str, object], *, force: bool
) -> tuple[Path, Path]:
    if not output.is_absolute():
        raise DeliveryWorkError("Report output must be an absolute folder path.")
    if output.is_symlink():
        raise DeliveryWorkError("Report output cannot use a symbolic link.")
    target = output.resolve(strict=False)
    if any(target == root or target.is_relative_to(root) for root in roots):
        raise DeliveryWorkError("Write delivery reports outside the project folder.")
    try:
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        if target.is_symlink() or not target.is_dir():
            raise DeliveryWorkError("Report output must be a real directory.")
        paths = (target / "delivery.json", target / "delivery.html")
        if not force and any(path.exists() or path.is_symlink() for path in paths):
            raise DeliveryWorkError("Delivery report already exists; use --force to replace it.")
        rendered = render_delivery_report(report)
        serialized = (
            json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )
        from codespyglass.scan import _atomic_write_artifacts

        _atomic_write_artifacts({paths[0]: (serialized, False), paths[1]: (rendered, False)})
        return paths
    except (OSError, ValueError) as exc:
        if isinstance(exc, DeliveryWorkError):
            raise
        raise DeliveryWorkError("The delivery report could not be written safely.") from None


def _validate_pack(path: Path) -> int:
    """Validate a local tracker pack without credentials, network, or project Git."""
    descriptor: int | None = None
    try:
        if path.is_symlink():
            raise DeliveryEvidenceError("Tracker evidence pack must be a regular file.")
        descriptor = os.open(
            path,
            os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0),
        )
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 64 * 1024 * 1024:
            raise DeliveryEvidenceError(
                "Tracker evidence pack must be a regular file under 64 MiB."
            )
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            payload = stream.read(64 * 1024 * 1024 + 1)
        pack = parse_evidence_pack(payload)
        record_count = (
            len(pack.items)
            + len(pack.fields)
            + len(pack.events)
            + len(pack.effort)
            + len(pack.links)
        )
        print(
            f"Valid tracker evidence pack: {pack.provider}; {pack.completeness}; "
            f"{len(pack.items)} items, {len(pack.events)} history events, "
            f"{len(pack.effort)} effort records, {len(pack.links)} commit links "
            f"({record_count} records total)."
        )
        print("Validation is local only; no credentials or network access were used.")
        return 0
    except (OSError, DeliveryEvidenceError) as exc:
        message = (
            str(exc)
            if isinstance(exc, DeliveryEvidenceError)
            else "the tracker evidence pack could not be read safely"
        )
        print(f"codespyglass delivery validate: {message}", file=sys.stderr)
        return 2
    finally:
        if descriptor is not None:
            os.close(descriptor)


def run_delivery_command(args: Any) -> int:
    """Execute an offline delivery command; target Git history remains untouched."""
    if getattr(args, "delivery_command", None) not in {"commits", "classify", "report", "validate"}:
        print(
            "Use codespyglass delivery {commits|classify|report|validate} --help.", file=sys.stderr
        )
        return 2
    if args.delivery_command == "validate":
        return _validate_pack(args.pack)
    try:
        root = _root(args.path)
        history = collect_delivery_history(root)
        if args.delivery_command == "commits":
            if history.status == "unavailable":
                raise DeliveryWorkError(
                    "This folder has no readable local Git history; no commits were listed."
                )
            events = _overlay(args, history)
            decisions = latest_decisions(events)
            print(f"History: {history.status}; eligible local commits: {len(history.commits)}")
            print("COMMIT\tUTC COMMITTER TIME\tCATEGORY")
            for commit in history.commits:
                decision = decisions.get((commit.repository_id, commit.object_format, commit.oid))
                category = decision.category if decision is not None else "Unknown"
                print(f"{commit.oid}\t{commit.committed_at}\t{category}")
            print("Commit counts describe recorded activity, not work hours or effort.")
            if history.reasons:
                for reason in history.reasons:
                    print(f"Coverage: {reason}", file=sys.stderr)
            return 0 if history.status == "completed" else 1
        if history.status == "unavailable":
            raise DeliveryWorkError("This folder has no readable local Git history.")
        if args.delivery_command == "classify":
            oid = args.commit.lower()
            selected_commit = next((item for item in history.commits if item.oid == oid), None)
            if selected_commit is None:
                raise DeliveryWorkError(
                    "Commit is not in the collected eligible local HEAD history; check the full object ID or history limits."
                )
            overlay_path, event = append_classification(
                selected_commit,
                cast(WorkCategory, args.category),
                args.reviewer,
                args.rationale,
                path=args.overlay,
                target=root,
            )
            print(
                f"Reviewed {event.category} decision appended for commit {selected_commit.oid[:12]} in the private overlay."
            )
            print(f"Overlay: {overlay_path}")
            print("No Git tag, note, branch, or commit was written.")
            return 0
        additional_roots = tuple(_root(path) for path in args.repository)
        roots = (root, *additional_roots)
        histories = (history, *(collect_delivery_history(item) for item in additional_roots))
        if args.overlay is not None:
            if len(args.overlay) != len(histories):
                raise DeliveryWorkError(
                    "Provide one --overlay for each selected repository, in the same order."
                )
            overlay_paths = tuple(args.overlay)
        else:
            overlay_paths = (None,) * len(histories)
        events = tuple(
            event
            for item, repo_history, overlay_path in zip(
                roots, histories, overlay_paths, strict=True
            )
            for event in load_classification_overlay(
                repo_history.repository_id, path=overlay_path, target=item
            )
        )
        report = build_work_mix(
            histories,
            tuple(dict.fromkeys(events)),
            as_of=getattr(args, "as_of", None) or datetime.now(UTC),
        )
        json_path, html_path = _write_report(args.output, roots, report, force=args.force)
        print(f"Delivery work report: {html_path}")
        print(f"Machine-readable data: {json_path}")
        print(
            f"Status: {report['status']}; Unknown remains in each denominator. "
            "Tracker links and effort comparisons are not included."
        )
        return 0 if report["status"] == "completed" else 1
    except (DeliveryWorkError, OSError) as exc:
        message = (
            str(exc)
            if isinstance(exc, DeliveryWorkError)
            else "local delivery data was unavailable"
        )
        print(f"codespyglass delivery: {message}", file=sys.stderr)
        return 2
