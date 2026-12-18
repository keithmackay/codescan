import json

import pytest

from codespyglass.identity_mapping import load_identity_mapping


def test_loads_explicit_author_alias_mapping_case_insensitively(tmp_path):
    path = tmp_path / "mapping.json"
    path.write_text(
        json.dumps(
            {
                "format_version": 1,
                "mappings": [
                    {
                        "name": "A. Lovelace",
                        "email": "ADA@EXAMPLE.INVALID",
                        "canonical_name": "Ada Lovelace",
                        "canonical_email": "ada@example.invalid",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    assert load_identity_mapping(path) == {
        ("a. lovelace", "ada@example.invalid"): ("Ada Lovelace", "ada@example.invalid")
    }


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"format_version": 2, "mappings": []}, "unsupported format version"),
        ({"format_version": 1, "mappings": ["not an object"]}, "entries must be objects"),
        (
            {
                "format_version": 1,
                "mappings": [
                    {"name": "Ada", "email": "ada@example.invalid", "canonical_name": "Ada"}
                ],
            },
            "require nonempty",
        ),
    ],
)
def test_rejects_invalid_mapping_shapes(tmp_path, payload, message):
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_identity_mapping(path)


def test_rejects_duplicate_author_pairs(tmp_path):
    path = tmp_path / "mapping.json"
    entry = {
        "name": "Ada",
        "email": "ada@example.invalid",
        "canonical_name": "Ada Lovelace",
        "canonical_email": "ada@example.invalid",
    }
    path.write_text(json.dumps({"format_version": 1, "mappings": [entry, entry]}), encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate author pair"):
        load_identity_mapping(path)
