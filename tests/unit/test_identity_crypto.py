import json
import os
from datetime import UTC, datetime

import pytest

from codespyglass.identity_crypto import decrypt_identity_map, developer_id, encrypt_identity_map


def test_encrypt_decrypt_round_trip_and_wrong_seed_rejected():
    identities = {"DEV-123": {"name": "Ada Example", "email": "ada@example.invalid"}}
    encrypted = encrypt_identity_map(identities, "correct horse battery staple")
    assert "ada@example.invalid" not in encrypted
    assert decrypt_identity_map(encrypted, "correct horse battery staple") == identities
    with pytest.raises(ValueError, match="decrypt"):
        decrypt_identity_map(encrypted, "wrong seed")


def test_envelope_is_versioned_and_randomized():
    data = {"DEV-1": {"name": "Grace", "email": "grace@example.invalid"}}
    first = encrypt_identity_map(data, "seed")
    second = encrypt_identity_map(data, "seed")
    assert json.loads(first)["format_version"] == 1
    assert first != second


def test_developer_ids_are_stable_unique_and_do_not_reveal_identity():
    seed = "a user supplied seed"
    first = developer_id("Ada Lovelace", "ada@example.invalid", seed)
    assert first == developer_id("Ada Lovelace", "ada@example.invalid", seed)
    assert first != developer_id("Grace Hopper", "grace@example.invalid", seed)
    assert "ada" not in first.lower()


def test_scan_writes_pseudonymous_activity_and_encrypted_map(tmp_path):
    import json
    import subprocess

    from codespyglass.identity_mapping import load_identity_mapping
    from codespyglass.scan import write_scan

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Secret Name"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "private@example.invalid"], check=True
    )
    (repo / "main.py").write_text("print('hello')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "main.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "initial"], check=True)
    output = tmp_path / "out"
    mapping_path = repo / "developer-map.json"
    mapping_path.write_text(
        json.dumps(
            {
                "format_version": 1,
                "mappings": [
                    {
                        "name": "Secret Name",
                        "email": "private@example.invalid",
                        "canonical_name": "Ada Lovelace",
                        "canonical_email": "ada@example.invalid",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    write_scan(
        repo,
        output,
        identity_seed="seed phrase",
        identity_mapping=load_identity_mapping(mapping_path),
        identity_mapping_path=mapping_path,
    )

    report = (output / "report.md").read_text(encoding="utf-8")
    encrypted = (output / "developer-identities.enc.json").read_text(encoding="utf-8")
    results = (output / "results.json").read_text(encoding="utf-8")
    assert "DEV-" in report
    assert "Secret Name" not in report
    assert "private@example.invalid" not in report
    assert "private@example.invalid" not in encrypted
    assert "private@example.invalid" not in results
    assert "developer-map.json" not in results
    mapping = decrypt_identity_map(encrypted, "seed phrase")
    identity = next(iter(mapping.values()))
    assert identity["email"] == "ada@example.invalid"
    assert (output / "results.json").exists()
    assert 'identity_mapping_file_excluded": true' in results
    assert len(json.loads(identity["aliases"])) == 1
    activity_by_year = json.loads(identity["activity_by_year"])
    assert activity_by_year[str(datetime.now(UTC).year)] == {"commits": 1, "files_changed": 1}
    assert "by year" in report


def test_explicit_mapping_groups_only_listed_author_aliases(tmp_path):
    import subprocess

    from codespyglass.analyzers.developer_activity import analyze_developer_activity

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    aliases = [
        ("A. Lovelace", "ada.old@example.invalid", "2024-03-01T10:00:00+00:00", "one.py"),
        ("Ada Lovelace", "ada@example.invalid", "2025-03-01T10:00:00+00:00", "two.py"),
    ]
    for name, email, authored_at, filename in aliases:
        (repo / filename).write_text("pass\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", filename], check=True)
        environment = {
            **os.environ,
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
            "GIT_AUTHOR_DATE": authored_at,
            "GIT_COMMITTER_DATE": authored_at,
        }
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-qm", f"add {filename}"],
            check=True,
            env=environment,
        )

    findings, identities, status = analyze_developer_activity(
        repo,
        "seed",
        identity_mapping={
            ("a. lovelace", "ada.old@example.invalid"): ("Ada Lovelace", "ada@example.invalid"),
            ("ada lovelace", "ada@example.invalid"): ("Ada Lovelace", "ada@example.invalid"),
        },
    )

    assert status == "completed"
    assert len(identities) == 1
    identity = next(iter(identities.values()))
    assert identity["commits"] == 2
    assert json.loads(identity["activity_by_year"]) == {
        "2024": {"commits": 1, "files_changed": 1},
        "2025": {"commits": 1, "files_changed": 1},
    }
    assert len(json.loads(identity["aliases"])) == 2
    assert "2024: 1 commit(s), 1 file change(s)" in findings[0].evidence[0].detail
