"""CSV renderer for file inventory."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.file_classification import classification_fields


def render_inventory_csv(items: Iterable[FileInventory]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    extra_fields = ("file_format", "file_category", "file_category_label", "classification_basis")
    writer.writerow(["path", "language", "loc", "blank_lines", "bytes", "is_binary", *extra_fields])
    for item in sorted(items, key=lambda row: (row.path.casefold(), row.path)):
        classified = classification_fields(item)
        writer.writerow(
            [
                item.path,
                item.language,
                item.loc,
                item.blank_lines,
                item.bytes,
                str(item.is_binary).lower(),
                *(classified[field] for field in extra_fields),
            ]
        )
    return buffer.getvalue()
