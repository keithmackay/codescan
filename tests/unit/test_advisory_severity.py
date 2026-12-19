import pytest

from codespyglass.advisory_severity import (
    advisory_severity,
    cvss3_base_score,
    cvss4_base_score,
    cvss_base_score,
    display_bucket,
    level_for_score,
    severity_level,
)
from codespyglass.analyzers.osv_scanner import normalize_osv_results

CRITICAL_V3 = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"
MEDIUM_V3 = "CVSS:3.1/AV:N/AC:H/PR:L/UI:R/S:C/C:L/I:L/A:N"
CRITICAL_V4 = "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N"


@pytest.mark.parametrize(
    ("vector", "score"),
    [
        (CRITICAL_V3, 9.8),
        (MEDIUM_V3, 4.4),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1),
        ("CVSS:3.1/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H", 7.8),
        ("CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H", 7.5),
        ("CVSS:3.1/AV:P/AC:H/PR:H/UI:R/S:U/C:L/I:N/A:N", 1.6),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0),
        # Temporal metrics after the base metrics do not change the base score.
        (CRITICAL_V3 + "/E:P/RL:O/RC:C", 9.8),
    ],
)
def test_cvss3_base_score_matches_the_specification(vector, score):
    assert cvss3_base_score(vector) == score


@pytest.mark.parametrize(
    "vector",
    [
        "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H",  # missing A
        "CVSS:3.1/AV:X/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",  # bad value
        "CVSS:3.1/AV:N/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",  # duplicate
        "CVSS:2.0/AV:N/AC:L/Au:N/C:P/I:P/A:P",
        "AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "",
    ],
)
def test_invalid_cvss3_vectors_have_no_score(vector):
    assert cvss3_base_score(vector) is None


@pytest.mark.parametrize(
    ("vector", "level"),
    [
        # Official v4.0 scores: 9.3, 8.5, 5.1 and 2.3; the approximation keeps the level.
        (CRITICAL_V4, "critical"),
        ("CVSS:4.0/AV:L/AC:L/AT:N/PR:L/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N", "high"),
        ("CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:P/VC:N/VI:N/VA:N/SC:L/SI:L/SA:N", "medium"),
        ("CVSS:4.0/AV:N/AC:H/AT:P/PR:L/UI:A/VC:L/VI:N/VA:N/SC:N/SI:N/SA:N", "low"),
        ("CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:N/VI:N/VA:N/SC:N/SI:N/SA:N", "none"),
    ],
)
def test_cvss4_approximation_levels(vector, level):
    score = cvss4_base_score(vector)
    assert score is not None
    assert level_for_score(score) == level


def test_cvss4_approximation_is_conservative_about_attack_requirements():
    present = "CVSS:4.0/AV:N/AC:L/AT:P/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N"
    assert cvss4_base_score(present) == cvss4_base_score(CRITICAL_V4) == 9.8
    assert cvss4_base_score("CVSS:4.0/AV:N/AC:L/PR:N/UI:N/VC:H/VI:H/VA:H") is None


@pytest.mark.parametrize(
    ("score", "level"),
    [(0.0, "none"), (0.1, "low"), (3.9, "low"), (4.0, "medium"), (6.9, "medium")]
    + [(7.0, "high"), (8.9, "high"), (9.0, "critical"), (10.0, "critical")],
)
def test_score_levels(score, level):
    assert level_for_score(score) == level


def test_numeric_scores_are_accepted():
    assert cvss_base_score("8.1") == 8.1
    assert cvss_base_score("10") == 10.0
    assert cvss_base_score("11") is None
    assert cvss_base_score("high") is None


def _ghsa_with_database_specific():
    return {
        "id": "GHSA-aaaa-bbbb-cccc",
        "aliases": ["CVE-2026-0001"],
        "database_specific": {"severity": "MODERATE", "cwe_ids": ["CWE-79"]},
        "affected": [{"package": {"ecosystem": "npm", "name": "example"}}],
    }


def test_ghsa_text_rating_maps_moderate_to_medium():
    resolved = advisory_severity(_ghsa_with_database_specific())
    assert (resolved.level, resolved.source) == ("medium", "database_specific")
    assert resolved.cvss_score is None and resolved.cvss_vector is None


def test_cvss_vector_wins_over_database_specific_and_is_kept_separately():
    record = _ghsa_with_database_specific() | {
        "severity": [{"type": "CVSS_V3", "score": CRITICAL_V3}]
    }
    resolved = advisory_severity(record)
    assert resolved.level == "critical"
    assert resolved.cvss_score == 9.8
    assert resolved.cvss_vector == CRITICAL_V3
    assert resolved.source == "cvss_v3"


def test_cvss_v3_only_record():
    resolved = advisory_severity(
        {"id": "PYSEC-2026-1", "severity": [{"type": "CVSS_V3", "score": MEDIUM_V3}]}
    )
    assert (resolved.level, resolved.cvss_score, resolved.cvss_vector) == (
        "medium",
        4.4,
        MEDIUM_V3,
    )


def test_cvss_v4_only_record():
    resolved = advisory_severity(
        {"id": "GO-2026-0001", "severity": [{"type": "CVSS_V4", "score": CRITICAL_V4}]}
    )
    assert (resolved.level, resolved.source, resolved.cvss_vector) == (
        "critical",
        "cvss_v4",
        CRITICAL_V4,
    )


def test_highest_computed_cvss_is_used():
    resolved = advisory_severity(
        {
            "id": "GHSA-dddd-eeee-ffff",
            "severity": [
                {"type": "CVSS_V3", "score": MEDIUM_V3},
                {"type": "CVSS_V4", "score": CRITICAL_V4},
            ],
        }
    )
    assert resolved.level == "critical"
    assert resolved.cvss_vector == CRITICAL_V4


def test_ubuntu_rating_record():
    record = {
        "id": "UBUNTU-CVE-2026-0002",
        "severity": [{"type": "Ubuntu", "score": "medium"}],
        "affected": [{"ecosystem_specific": {"binaries": [{"name": "libexample"}]}}],
    }
    resolved = advisory_severity(record)
    assert (resolved.level, resolved.source, resolved.cvss_vector) == (
        "medium",
        "severity_rating",
        None,
    )
    negligible = {"id": "UBUNTU-X", "severity": [{"type": "Ubuntu", "score": "negligible"}]}
    assert advisory_severity(negligible).level == "low"


def test_ecosystem_specific_fallback_takes_the_highest():
    record = {
        "id": "DEBIAN-2026-1",
        "affected": [
            {"ecosystem_specific": {"severity": "low"}},
            {"ecosystem_specific": {"severity": "HIGH"}},
            {"ecosystem_specific": "not a mapping"},
        ],
    }
    assert advisory_severity(record).level == "high"
    assert advisory_severity(record).source == "ecosystem_specific"


def test_record_with_nothing_is_unknown():
    for record in (
        {"id": "OSV-2026-1"},
        {"id": "OSV-2026-2", "severity": [{"type": "CVSS_V3", "score": "garbage"}]},
        {"id": "OSV-2026-3", "severity": "not a list", "database_specific": {"severity": 7}},
    ):
        resolved = advisory_severity(record)
        assert resolved.level is None and resolved.source is None


def test_osv_scanner_group_max_severity():
    groups = [
        {"ids": ["GHSA-other"], "max_severity": "9.9"},
        {"ids": ["GHSA-aaaa-bbbb-cccc"], "aliases": ["CVE-2026-0001"], "max_severity": "7.5"},
    ]
    resolved = advisory_severity(_ghsa_with_database_specific(), groups)
    assert (resolved.level, resolved.cvss_score, resolved.source) == (
        "high",
        7.5,
        "osv_scanner_max_severity",
    )
    # A group matched by alias contributes too; an empty max_severity does not.
    assert (
        advisory_severity(
            {"id": "X", "aliases": ["CVE-1"]}, [{"aliases": ["CVE-1"], "max_severity": "3.1"}]
        ).level
        == "low"
    )
    assert advisory_severity({"id": "X"}, [{"ids": ["X"], "max_severity": ""}]).level is None


@pytest.mark.parametrize(
    ("stored", "bucket"),
    [
        ("CRITICAL", "critical"),
        ("MODERATE", "medium"),
        ("CVSS_V3: 8.1", "high"),
        (f"CVSS_V3: {CRITICAL_V3}", "critical"),
        (MEDIUM_V3, "medium"),
        ("none", "low"),
        ("whatever", "unknown"),
        (None, "unknown"),
    ],
)
def test_legacy_stored_values_are_bucketed(stored, bucket):
    assert display_bucket(stored) == bucket


def test_severity_level_keeps_none():
    assert severity_level("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N") == "none"


def test_normalized_records_never_carry_a_raw_vector_as_severity(tmp_path):
    vulnerabilities = [
        {"id": "GHSA-v3", "severity": [{"type": "CVSS_V3", "score": CRITICAL_V3}]},
        {"id": "GHSA-v4", "severity": [{"type": "CVSS_V4", "score": CRITICAL_V4}]},
        _ghsa_with_database_specific(),
        {"id": "OSV-none"},
    ]
    payload = {
        "results": [
            {
                "source": {"path": str(tmp_path / "package-lock.json")},
                "packages": [
                    {
                        "package": {"name": "example", "version": "1.0.0", "ecosystem": "npm"},
                        "vulnerabilities": vulnerabilities,
                        "groups": [{"ids": ["OSV-none"], "max_severity": ""}],
                    }
                ],
            }
        ]
    }
    records = {item.advisory_id: item for item in normalize_osv_results(payload, tmp_path)}
    assert records["GHSA-v3"].severity == "critical"
    assert records["GHSA-v3"].to_dict()["cvss_vector"] == CRITICAL_V3
    assert records["GHSA-v3"].to_dict()["cvss_score"] == 9.8
    assert records["GHSA-v4"].severity == "critical"
    assert records["GHSA-aaaa-bbbb-cccc"].severity == "medium"
    assert records["OSV-none"].severity is None
    assert all("CVSS" not in (item.severity or "") for item in records.values())
