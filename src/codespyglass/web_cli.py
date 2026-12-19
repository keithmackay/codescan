"""Standalone website CLI. All optional installation is explicit."""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

from codespyglass import TAGLINE, program_name
from codespyglass.contact_prompt import (
    ContactPromptCancelled,
    collect_run_contact,
    require_saved_run_contact,
)
from codespyglass.run_contact import RunContact, RunContactError
from codespyglass.web_assessment import assess_website, write_website_report
from codespyglass.web_runtime import WebRuntimeError, prepare_runtime, runtime_status
from codespyglass.web_targets import PublicURLRejected


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["tools"]:
        parser = argparse.ArgumentParser(prog=program_name("codespyglass-web") + " tools")
        parser.add_argument("action", choices=["prepare", "status"])
        options = parser.parse_args(arguments[1:])
        try:
            if options.action == "prepare":
                print(
                    "Preparing locked website tools and Chromium. This downloads optional software; it can take several minutes.",
                    file=sys.stderr,
                )
            result = prepare_runtime() if options.action == "prepare" else runtime_status()
        except WebRuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        except OSError:
            print(
                "Website tools cache could not be read or written. Check folder permissions and available space.",
                file=sys.stderr,
            )
            return 1
        except (KeyboardInterrupt, EOFError):
            print("Website preparation cancelled.", file=sys.stderr)
            return 130
        print(json.dumps(result, indent=2))
        return 0 if result["prepared"] else 1
    parser = argparse.ArgumentParser(
        prog=program_name("codespyglass-web"),
        description=f"CodeSpyglass: {TAGLINE}. Assess a public website without source access. Local Lighthouse + axe-core run by default; --pagespeed explicitly sends the URL to Google.",
    )
    parser.add_argument("url", nargs="?")
    parser.add_argument("--output", type=Path)
    for tool in ("lighthouse", "axe", "pagespeed"):
        parser.add_argument("--" + tool, action="store_true")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include local tools and hosted PageSpeed (sends target URL to Google).",
    )
    parser.add_argument("--device", choices=["mobile", "desktop"], default="mobile")
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for the URL, optional hosted check and report contact.",
    )
    parser.add_argument("--contact-name")
    parser.add_argument("--contact-email")
    parser.add_argument("--contact-phone")
    parser.add_argument(
        "--use-saved-contact",
        action="store_true",
        help="use the locally saved contact; unattended runs do not prompt",
    )
    parser.add_argument(
        "--browser",
        type=Path,
        help="Explicit alternate Chromium executable; its actual version and comparison limits are recorded.",
    )
    parser.add_argument(
        "--finding-detail",
        action="store_true",
        help="Keep page-specific evidence for each local finding (element selectors, short "
        "HTML excerpts, resource URLs without queries, axe failure summaries). Off by "
        "default; review the report before sharing.",
    )
    parser.add_argument("--open", action="store_true", help="Open the resulting local HTML report.")
    options = parser.parse_args(arguments)
    try:
        contact = None
        supplied_contact = any(
            value is not None
            for value in (options.contact_name, options.contact_email, options.contact_phone)
        )
        if options.use_saved_contact and supplied_contact:
            raise ValueError(
                "--use-saved-contact cannot be combined with --contact-name, --contact-email or --contact-phone"
            )
        if options.interactive:
            contact = collect_run_contact(
                input,
                print,
                name=options.contact_name,
                email=options.contact_email,
                phone=options.contact_phone,
                require_saved=options.use_saved_contact,
            )
            if not options.url:
                options.url = input("Public website URL (https://...): ").strip()
            if not any((options.all, options.lighthouse, options.axe, options.pagespeed)):
                options.lighthouse = options.axe = True
                options.pagespeed = input(
                    "Also send this public URL to Google PageSpeed Insights? [y/N]: "
                ).strip().lower() in {"y", "yes"}
                if not options.finding_detail:
                    options.finding_detail = input(
                        "Also keep page-specific evidence for each finding (element HTML "
                        "excerpts, selectors and resource URLs) in the report? Review it "
                        "before sharing. [y/N]: "
                    ).strip().lower() in {"y", "yes"}
        elif options.use_saved_contact:
            contact = require_saved_run_contact()
        elif supplied_contact:
            contact = RunContact(options.contact_name, options.contact_email, options.contact_phone)
        if not options.url:
            parser.error("Provide a public URL or use --interactive.")
        selected = [
            tool
            for tool in ("lighthouse", "axe", "pagespeed")
            if options.all or getattr(options, tool)
        ]
        if not selected:
            selected = ["lighthouse", "axe"]
        output = options.output or Path.cwd() / (
            "website-assessment-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        )
        payload = assess_website(
            options.url,
            selected,
            device=options.device,
            contact=contact,
            pagespeed_key=os.environ.get("PAGESPEED_API_KEY"),
            browser=options.browser,
            finding_detail=options.finding_detail,
        )
        report = write_website_report(payload, output)
        print("Website assessment: " + payload["status"])
        print("Report: " + str(report))
        if options.open:
            webbrowser.open(report.as_uri())
        return 0 if payload["status"] in {"completed", "partial"} else 1
    except (PublicURLRejected, WebRuntimeError, RunContactError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError:
        print(
            "The website report could not be written. Check the output folder and available space.",
            file=sys.stderr,
        )
        return 1
    except (EOFError, KeyboardInterrupt, ContactPromptCancelled):
        print("Website assessment cancelled.", file=sys.stderr)
        return 130


def entrypoint() -> None:
    from codespyglass import legacy_names

    legacy_names.startup()
    raise SystemExit(main())


if __name__ == "__main__":
    entrypoint()
