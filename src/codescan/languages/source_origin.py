"""Conservative, auditable path rules for generated and third-party source.

These labels do not assert authorship. ``project`` means no reviewed artifact
rule matched. Raw measurements remain available for every parsed source file.
No source contents, filesystem access or package execution is used here.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Literal

SourceOrigin = Literal["project", "generated", "vendor", "unknown"]
_SCRIPT_SUFFIXES = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx"}
_VENDOR_DIRECTORIES = {"node_modules", "vendor", "third_party", "third-party", "3rdparty"}
_AUTHOR_DIRECTORIES = {"src", "source", "test", "tests", "spec", "specs"}


def _dotnet_build_path(parts: tuple[str, ...]) -> bool:
    """Require build context or a known NuGet/MSBuild output name."""
    directories, filename = parts[:-1], parts[-1]
    for index, directory in enumerate(directories):
        if directory not in {"bin", "obj"}:
            continue
        tail = directories[index + 1 :]
        if any(
            re.fullmatch(r"net(?:standard|coreapp)?\d+(?:\.\d+)*(?:-[a-z0-9.]+)?", p) for p in tail
        ):
            return True
        if (
            tail
            and tail[0] in {"debug", "release"}
            and filename.endswith(
                (
                    ".dll",
                    ".pdb",
                    ".exe",
                    ".deps.json",
                    ".runtimeconfig.json",
                    ".cache",
                    ".assemblyinfo.cs",
                    ".assemblyattributes.cs",
                    ".g.cs",
                    ".filelistabsolute.txt",
                    ".generatedmsbuildeditorconfig.editorconfig",
                )
            )
        ):
            return True
        if directory == "obj" and (
            filename in {"project.assets.json", "project.nuget.cache"}
            or filename.endswith((".nuget.g.props", ".nuget.g.targets", ".nuget.dgspec.json"))
            or (".csproj." in filename and filename.endswith(".cache"))
        ):
            return True
    return False


def classify_source_origin(path: str) -> tuple[SourceOrigin, str | None]:
    """Return a label and fixed rule explanation, without guessing from code size.

    ``assets``, ``lib`` and ``build`` alone are deliberately insufficient: these
    frequently contain maintained application source.
    """
    normalized = path.replace("\\", "/")
    if not normalized:
        return "project", None
    unavailable = "Path is outside the bounded relative-path classification rules."
    if len(normalized) > 4096:
        return "unknown", unavailable
    relative = PurePosixPath(normalized)
    if (
        not relative.parts
        or len(relative.parts) > 128
        or relative.is_absolute()
        or ".." in relative.parts
        or relative.parts[0].endswith(":")
    ):
        return "unknown", unavailable
    parts = tuple(part.lower() for part in relative.parts)
    directories = parts[:-1]
    filename = parts[-1]
    if any(part in _VENDOR_DIRECTORIES for part in directories) or any(
        directories[index : index + 2]
        in {("wwwroot", "lib"), ("public", "lib"), ("public", "libs")}
        for index in range(len(directories) - 1)
    ):
        return "vendor", "Conventional third-party dependency directory."
    if _dotnet_build_path(parts):
        return "generated", "Recognized .NET/NuGet/MSBuild output path or artifact name."
    if filename.endswith((".min.js", ".min.mjs", ".min.cjs")):
        return "generated", "Explicit minified JavaScript filename."
    if filename.endswith(
        (
            ".g.cs",
            ".g.i.cs",
            ".generated.cs",
            ".designer.cs",
            ".generated.js",
            ".pb.go",
            "_pb2.py",
            "_pb2_grpc.py",
        )
    ):
        return "generated", "Conventional generated-code filename."
    if relative.suffix.lower() in _SCRIPT_SUFFIXES:
        for index, directory in enumerate(directories):
            if directory in {"dist", "distreference", ".next", ".nuxt", ".output"} and not any(
                parent in _AUTHOR_DIRECTORIES for parent in directories[:index]
            ):
                return (
                    "generated",
                    "Script in a conventional compiled or reference-output directory.",
                )
        if any(
            directories[index : index + 3] == ("build", "static", "js")
            for index in range(len(directories) - 2)
        ):
            return "generated", "Script in a conventional web build output directory."
    return "project", None
