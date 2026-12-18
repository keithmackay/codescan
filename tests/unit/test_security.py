from codespyglass.analyzers.security import analyze_python_security


def test_python_security_detects_selected_apis_with_aliases_and_no_source_excerpt(tmp_path):
    (tmp_path / "app.py").write_text(
        "import pickle as pk\n"
        "from subprocess import run as run_cmd\n"
        "from builtins import eval as evaluate\n"
        "import yaml as y\n"
        "from yaml import Loader as UnsafeLoaderAlias\n"
        "import os as operating_system\n"
        "from os import popen as shell_pipe\n"
        "import tempfile as temp\n"
        "from tempfile import mktemp as insecure_temp_name\n"
        "import requests as req\n"
        "from requests import post as post_request\n"
        "import urllib3 as u3\n"
        "from ssl import CERT_NONE as NO_CERT_CHECK\n"
        "import hashlib as hashes\n"
        "from hashlib import new as new_hash\n"
        "def handle(payload, command):\n"
        "    evaluate(payload)\n"
        "    pk.loads(payload)\n"
        "    run_cmd(command, shell=True)\n"
        "    y.load(payload)\n"
        "    y.load(payload, Loader=UnsafeLoaderAlias)\n"
        "    operating_system.system(command)\n"
        "    shell_pipe(command)\n"
        "    temp.mktemp()\n"
        "    insecure_temp_name()\n"
        "    req.get(url, verify=False)\n"
        "    post_request(url, verify=False)\n"
        "    u3.PoolManager(cert_reqs=NO_CERT_CHECK)\n"
        "    u3.ProxyManager(cert_reqs='CERT_NONE')\n"
        "    hashes.md5(payload)\n"
        "    new_hash('SHA1', payload)\n",
        encoding="utf-8",
    )

    findings, status, message = analyze_python_security(tmp_path)

    by_id = {finding.id: finding for finding in findings}
    assert status == "completed"
    assert "8 syntax-only security rules" in message
    assert "legacy Python check" in message
    assert "reported separately by the language packs" in message
    assert set(by_id) == {
        "SEC-PY-DYNAMIC-EXEC-001",
        "SEC-PY-PICKLE-LOAD-001",
        "SEC-PY-SUBPROCESS-SHELL-001",
        "SEC-PY-OS-SHELL-001",
        "SEC-PY-TEMPFILE-MKTEMP-001",
        "SEC-PY-TLS-VERIFY-DISABLED-001",
        "SEC-PY-HASH-WEAK-001",
        "SEC-PY-YAML-UNSAFE-LOAD-001",
    }
    assert all(item.evidence[0].path == "app.py" for item in by_id.values())
    assert "line 17" in by_id["SEC-PY-DYNAMIC-EXEC-001"].evidence[0].detail
    assert "evaluate" not in str(by_id["SEC-PY-DYNAMIC-EXEC-001"].evidence[0].detail)
    assert "payload" not in str(findings)
    assert len(by_id["SEC-PY-YAML-UNSAFE-LOAD-001"].evidence) == 2
    assert len(by_id["SEC-PY-OS-SHELL-001"].evidence) == 2
    assert len(by_id["SEC-PY-TEMPFILE-MKTEMP-001"].evidence) == 2
    assert len(by_id["SEC-PY-TLS-VERIFY-DISABLED-001"].evidence) == 4
    assert len(by_id["SEC-PY-HASH-WEAK-001"].evidence) == 2
    assert "pyyaml.org" in str(by_id["SEC-PY-YAML-UNSAFE-LOAD-001"].limitations)
    assert all(any("not proof" in limit for limit in finding.limitations) for finding in findings)


def test_python_security_does_not_match_safe_patterns_comments_or_strings(tmp_path):
    (tmp_path / "safe.py").write_text(
        "import subprocess\n"
        "import pickle\n"
        "import yaml\n"
        "import os\n"
        "import tempfile\n"
        "import requests\n"
        "import urllib3\n"
        "import hashlib\n"
        "from yaml import SafeLoader as SafeLoaderAlias\n"
        "def handle(value):\n"
        "    text = 'eval(value), pickle.loads(value), shell=True'\n"
        "    text += 'os.system(value)'\n"
        "    text += 'tempfile.mktemp()'\n"
        "    # eval(value) and subprocess.run(value, shell=True)\n"
        "    subprocess.run(['echo', value], shell=False)\n"
        "    return pickle.dumps(value)\n"
        "    yaml.load(value, Loader=yaml.SafeLoader)\n"
        "    yaml.load(value, Loader=SafeLoaderAlias)\n"
        "    yaml.load(value, **options)\n"
        "    yaml.safe_load(value)\n"
        "    tempfile.mkstemp()\n"
        "    tempfile.NamedTemporaryFile()\n"
        "    requests.get(url, verify=True)\n"
        "    requests.get(url, verify=check_certificates)\n"
        "    urllib3.PoolManager(cert_reqs='CERT_REQUIRED')\n"
        "    hashlib.sha256(value)\n"
        "    hashlib.md5(value, usedforsecurity=False)\n"
        "    hashlib.new('md5', value, usedforsecurity=False)\n",
        encoding="utf-8",
    )

    findings, status, _ = analyze_python_security(tmp_path)

    assert findings == []
    assert status == "completed"


def test_python_security_reports_parse_failure_as_partial_without_echoing_content(tmp_path):
    (tmp_path / "broken.py").write_text(
        "SECRET_SAMPLE = 'private'\ndef broken(:\n", encoding="utf-8"
    )

    findings, status, message = analyze_python_security(tmp_path)

    failure = next(item for item in findings if item.id == "SEC-PY-PARSE-001")
    assert status == "partial"
    assert "1 could not be parsed" in message
    assert failure.evidence[0].path == "broken.py"
    assert "private" not in str(failure)


def test_python_security_skips_when_no_python_source_exists(tmp_path):
    (tmp_path / "main.js").write_text("eval(value);", encoding="utf-8")

    findings, status, message = analyze_python_security(tmp_path)

    assert findings == []
    assert status == "skipped"
    assert "legacy Python security check" in message
    assert "reported separately by the language packs" in message
    assert "unsupported for other languages" not in message
