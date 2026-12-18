import pytest

from codespyglass.insights.import_packages import (
    AMBIGUOUS,
    BUILTIN,
    LOCAL,
    NO_INVENTORY,
    NOT_INVENTORIED,
    PackageIndex,
    map_imports,
    python_import_names,
)
from codespyglass.insights.module_graph import ExternalImport


def _index(*rows, **kwargs):
    return PackageIndex.from_inventory(
        [{"ecosystem": ecosystem, "name": name} for ecosystem, name in rows], **kwargs
    )


def _one(family, spec, index, **kwargs):
    found, coverage = map_imports([ExternalImport("src/a.x", family, spec, 3, **kwargs)], index)
    return found, next(iter(coverage.values()), {})


@pytest.mark.parametrize(
    ("spec", "package", "confidence"),
    [
        ("requests", "requests", "exact"),
        ("requests.adapters", "requests", "exact"),
        ("google.cloud.storage", "google-cloud-storage", "exact"),  # namespace package
        ("azure.storage.blob", "azure-storage-blob", "exact"),
        ("ruamel.yaml", "ruamel-yaml", "exact"),
        ("typing_extensions", "typing-extensions", "exact"),  # PEP 503 `_` / `-`
        ("yaml", "pyyaml", "mapped"),
        ("cv2", "opencv-python-headless", "mapped"),
        ("PIL.Image", "pillow", "mapped"),
        ("sklearn.linear_model", "scikit-learn", "mapped"),
        ("bs4", "beautifulsoup4", "mapped"),
        ("dateutil.parser", "python-dateutil", "mapped"),
    ],
)
def test_python_exact_then_curated_mapping(spec, package, confidence):
    index = _index(
        ("pypi", "requests"),
        ("pypi", "google-cloud-storage"),
        ("pypi", "azure-storage-blob"),
        ("pypi", "ruamel.yaml"),
        ("pypi", "typing_extensions"),
        ("pypi", "PyYAML"),
        ("pypi", "opencv-python-headless"),
        ("pypi", "Pillow"),
        ("pypi", "scikit-learn"),
        ("pypi", "beautifulsoup4"),
        ("pypi", "python-dateutil"),
    )
    found, coverage = _one("python", spec, index)
    assert [(row.package, row.confidence) for row in found] == [(package, confidence)]
    assert coverage["matched"][confidence] == 1


def test_python_stdlib_relative_and_unknown_imports_are_not_guessed():
    index = _index(("pypi", "requests"))
    assert _one("python", "os.path", index)[1]["ignored"] == {BUILTIN: 1}
    assert _one("python", "__future__.annotations", index)[1]["ignored"] == {BUILTIN: 1}
    assert _one("python", ".sibling", index)[1]["ignored"] == {LOCAL: 1}
    # `yaml` maps to PyYAML only when PyYAML is inventoried.
    found, coverage = _one("python", "yaml", index)
    assert not found and coverage["unmatched_reasons"] == {NOT_INVENTORIED: 1}
    found, coverage = _one("python", "fastapi", _index(("npm", "x")))
    assert coverage["unmatched_reasons"] == {NO_INVENTORY: 1}
    assert coverage["top_unmatched"] == [["fastapi", 1]]


def test_curated_python_table_is_data_with_a_scope_statement():
    table = python_import_names()
    assert table["yaml"] == ("PyYAML",) and "sklearn" in table and "PIL" in table


@pytest.mark.parametrize(
    ("spec", "package"),
    [
        ("lodash", "lodash"),
        ("lodash/merge", "lodash"),
        ("@scope/pkg", "@scope/pkg"),
        ("@scope/pkg/sub/path", "@scope/pkg"),
    ],
)
def test_javascript_bare_specifiers_map_to_package_names(spec, package):
    index = _index(("npm", "lodash"), ("npm", "@scope/pkg"))
    found, _ = _one("javascript", spec, index)
    assert [row.package for row in found] == [package]


@pytest.mark.parametrize(
    ("spec", "reason"),
    [
        ("node:fs", BUILTIN),
        ("fs/promises", BUILTIN),
        ("path", BUILTIN),
        ("./local", LOCAL),
        ("../up", LOCAL),
        ("@/components/x", LOCAL),
        ("~/utils", LOCAL),
        ("#internal", LOCAL),
        ("virtual:pwa-register", LOCAL),
    ],
)
def test_javascript_builtins_and_aliases_are_excluded(spec, reason):
    found, coverage = _one("javascript", spec, _index(("npm", "lodash")))
    assert not found and coverage["ignored"] == {reason: 1}


def test_javascript_type_only_flag_is_kept():
    found, _ = _one("javascript", "zod", _index(("npm", "zod")), type_only=True)
    assert found[0].type_only


def test_rust_crates_renames_std_and_inline_paths(tmp_path):
    index = _index(
        ("crates.io", "serde-json"),
        ("crates.io", "real-name"),
        rust_renames={"app": {"alias": "real-name"}},
        rust_local={"config"},
    )
    found, _ = _one("rust", "serde_json::Value", index)
    assert [(row.package, row.confidence) for row in found] == [("serde_json", "exact")]
    found, _ = map_imports([ExternalImport("app/src/lib.rs", "rust", "alias::X", 2)], index)
    assert [(row.package, row.confidence) for row in found] == [("real_name", "mapped")]
    assert _one("rust", "std::collections::HashMap", index)[1]["ignored"] == {BUILTIN: 1}
    assert _one("rust", "super::thing", index)[1]["ignored"] == {LOCAL: 1}
    assert _one("rust", "config::Settings", index)[1]["ignored"] == {LOCAL: 1}
    # A qualified path that names no inventoried crate is not counted as an import at all.
    found, coverage = _one("rust", "local_mod", index, inline=True)
    assert not found and coverage == {}


def test_go_longest_module_prefix_and_stdlib():
    index = _index(
        ("go", "github.com/aws/aws-sdk-go-v2"), ("go", "github.com/aws/aws-sdk-go-v2/service/s3")
    )
    found, _ = _one("go", "github.com/aws/aws-sdk-go-v2/service/s3/types", index)
    assert [row.package for row in found] == ["github.com/aws/aws-sdk-go-v2/service/s3"]
    assert _one("go", "net/http", index)[1]["ignored"] == {BUILTIN: 1}


def test_csharp_namespace_prefix_is_labelled_likely():
    index = _index(("nuget", "Newtonsoft.Json"), ("nuget", "Serilog"))
    found, _ = _one("csharp", "Newtonsoft.Json.Linq", index)
    assert [(row.package, row.confidence) for row in found] == [
        ("newtonsoft.json", "namespace-prefix")
    ]
    assert _one("csharp", "System.Text", index)[1]["ignored"] == {BUILTIN: 1}
    # `Serilog.Sinks` is not forced onto a package it does not prefix.
    found, coverage = _one("csharp", "Contoso.Internal", index)
    assert not found and coverage["unmatched"] == 1


def test_jvm_group_prefix_with_artifact_disambiguation_or_ambiguity():
    index = _index(
        ("maven", "com.fasterxml.jackson.core:jackson-databind"),
        ("maven", "com.fasterxml.jackson.core:jackson-core"),
        ("maven", "com.google.guava:guava"),
    )
    found, _ = _one("jvm", "com.fasterxml.jackson.core.databind.ObjectMapper", index)
    assert [row.package for row in found] == ["com.fasterxml.jackson.core:jackson-databind"]
    found, _ = _one("jvm", "com.google.guava.collect.ImmutableList", index)
    assert [(row.package, row.confidence) for row in found] == [
        ("com.google.guava:guava", "namespace-prefix")
    ]
    found, coverage = _one("jvm", "com.fasterxml.jackson.core.JsonParser", index)
    assert not found and coverage["unmatched_reasons"] == {AMBIGUOUS: 1}
    assert _one("jvm", "java.util.List", index)[1]["ignored"] == {BUILTIN: 1}


def test_php_declared_autoload_prefix_then_vendor_heuristic():
    index = _index(
        ("composer", "guzzlehttp/guzzle"),
        ("composer", "symfony/console"),
        ("composer", "symfony/http-foundation"),
        php_namespaces={"GuzzleHttp": "guzzlehttp/guzzle"},
    )
    found, _ = _one("php", "GuzzleHttp.Client", index)
    assert [(row.package, row.confidence) for row in found] == [
        ("guzzlehttp/guzzle", "namespace-prefix")
    ]
    found, _ = _one("php", "Symfony.Component.HttpFoundation.Request", index)
    assert [row.package for row in found] == ["symfony/http-foundation"]
    assert _one("php", "Exception", index)[1]["ignored"] == {BUILTIN: 1}
