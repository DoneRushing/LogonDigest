"""Synthetic reads only. Verify incomplete inputs cannot become successful exports."""

import json
import os
import warnings
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from ldap3.extend.standard.PagedSearch import paged_search_generator

from adapters import cli, graph, identity, legacy
from logondigest.comparison import summarize
from logondigest.exceptions import AuditError
from logondigest.models import Collection, Reason
from logondigest.validation import load_report


def source_args(path: Path):
    return [
        "--domain",
        "fiction.invalid",
        "--dc",
        "directory.invalid",
        "--user",
        "fixture",
        "--mode",
        "objects",
        "--no-acl",
        "--audit",
        str(path),
    ]


def fake_connection(status, rows):
    conn = Mock()
    conn.check_names = False
    conn.auto_referrals = False
    conn.raise_exceptions = False
    conn.strategy = SimpleNamespace(sync=True, thread_safe=False)

    def returned(**kw):
        assert kw.pop("generator") is True
        return paged_search_generator(conn, **kw)

    conn.extend.standard.paged_search = returned

    def search(*args, **kwargs):
        conn.response = rows
        conn.result = {"referrals": None, "result": status}
        return status == 0

    conn.search.side_effect = search
    return conn


@pytest.mark.parametrize(("status", "count"), [(0, 0), (50, 0), (0, 1), (4, 1)])
def test_completeness_status_before_export(status, count, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    row = {
        "type": "searchResEntry",
        "dn": "Fiction",
        "attributes": {"objectSid": "placeholder", "nTSecurityDescriptor": b"synthetic"},
    }
    conn = fake_connection(status, [row] * count)
    path = tmp_path / "audit.json"
    with (
        patch.object(legacy, "ldap_bind", return_value=conn),
        patch.object(legacy, "discover_contexts", return_value=("fiction", "cfg", "root")),
        patch.object(legacy, "load_attribute_map", return_value={}),
        patch.object(legacy, "load_rights_map", return_value={}),
        patch.object(graph, "parse_dacl", return_value=[]),
        patch.object(cli, "bh_upload") as submit,
    ):
        result = cli.main(source_args(path))
    conn.unbind.assert_called_once()
    submit.assert_not_called()
    assert not (tmp_path / "payload.json").exists()
    assert result == (1 if status else 0)
    if status:
        assert not path.exists()
        assert "Incomplete" in capsys.readouterr().err
    else:
        report = load_report(path)
        assert report.collection is Collection.COMPLETE
        assert len(report.items) == count
        assert "placeholder" not in path.read_text()
        assert summarize(report).coverage == ("100.0%" if count else "N/A")


@pytest.mark.parametrize("result", [None, {}, {"result": False}, {"result": 0, "referrals": ["x"]}])
def test_unconfirmed_final_response(result):
    c = Mock(result=result)
    c.extend.standard.paged_search.return_value = []
    with pytest.raises(AuditError):
        list(legacy.paged(c, "fixture", "fixture", []))


def test_unexpected_record_aborts_iteration():
    with pytest.raises(AuditError):
        list(legacy.paged(fake_connection(0, [{"type": "searchResRef"}]), "demo", "test", []))


@pytest.mark.parametrize("flag", ["--password", "-p", "--bh-pass", "--hashes", "-H", "--bh-token"])
def test_retired_secrets_are_rejected_without_echo(flag, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([flag, "sensitive-value"])
    assert exc.value.code == 2
    assert "sensitive-value" not in capsys.readouterr().err


def test_private_terminal_required(tmp_path):
    def would_echo(prompt):
        warnings.warn("cannot disable echo", cli.getpass.GetPassWarning, stacklevel=2)
        pytest.fail("No input after echo fallback")

    for failure in (would_echo, EOFError(), KeyboardInterrupt(), OSError()):
        with (
            patch.object(cli.getpass, "getpass", side_effect=failure),
            patch.object(cli, "_collect_target") as collect,
        ):
            assert cli.main(source_args(tmp_path / "review.json")) == 1
            collect.assert_not_called()
    with patch.object(cli.getpass, "getpass", return_value=" "), pytest.raises(AuditError):
        cli._secret("fixture")


def test_preflight_happens_before_prompts(tmp_path):
    old = tmp_path / "old.json"
    old.write_text("unchanged")
    with patch.object(cli.getpass, "getpass") as ask:
        assert cli.main(source_args(old)) == 1
        args = source_args(tmp_path / "audit.json")
        assert cli.main([*args, "--out", str(tmp_path / "audit.json")]) == 1
        assert cli.main([*args, "--zip"]) == 1
        assert cli.main([*args, "--prompt-token"]) == 1
        assert (
            cli.main(
                [
                    *args,
                    "--out",
                    str(tmp_path / "graph.json"),
                    "--zip",
                    "--schema",
                    str(tmp_path / "unknown"),
                ]
            )
            == 1
        )
        ask.assert_not_called()
    assert old.read_text() == "unchanged"


def test_repeated_rows_do_not_inflate_coverage_or_change_ids():
    key = b"fiction"
    ok = {"sid": "one", "sd": b"fiction"}
    unknown = {"sid": "two"}

    def convert(rows):
        with patch.object(graph, "parse_dacl", return_value=[]):
            _, report = graph.build_payload(
                rows, "fiction", {}, {}, {}, paths=False, identity_key=key
            )
            return report

    original = convert([ok, unknown])
    repeated = convert([unknown] + [ok] * 9)
    assert repeated.duplicates == 8
    assert set(original.items) == set(repeated.items)
    assert summarize(original).coverage == summarize(repeated).coverage == "50.0%"
    for rows in ([ok, {"sid": "one"}], [{"sid": "one"}, ok]):
        mixed = convert(rows)
        assert len(mixed.items) == 1
        assert mixed.items[0].reason is Reason.PARTIAL
    assert convert([{"dn": "fixture"}]).items[0].reason is Reason.PARTIAL
    with pytest.raises(AuditError):
        convert([{}])


def test_path_identity_is_scoped_and_stable():
    rows = [
        {"domain": f"{n}.invalid", "sid": str(n), "paths": {"profilePath": r"C:\local"}}
        for n in range(2)
    ]

    def scoped(data):
        return graph.build_payload(
            data, "fiction", {}, {}, {}, objects=False, read_acls=False, identity_key=b"demo"
        )[1]

    result = scoped(rows + rows)
    assert len(result.items) == 2
    assert set(result.items) == set(scoped(rows[::-1]).items)
    assert all(r.reason is Reason.LOCAL for r in result.items)
    assert not any(word in json.dumps(result.as_dict()) for word in ("invalid", "C:"))
    with pytest.raises(AuditError):
        scoped([{"paths": {"profilePath": "example"}}])


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory modes")
def test_shared_writable_identity_directory_is_rejected_before_key_creation():
    path = identity.identity_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o770)
    with pytest.raises(AuditError, match="identity store"):
        identity.load_identity_key()
    assert not path.exists()


def test_key_is_persistent_and_private(tmp_path):
    path = identity.identity_path()
    with patch.object(Path, "home", return_value=tmp_path):
        assert identity.load_identity_key() == identity.load_identity_key()
    assert len(path.read_bytes()) == 32
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
        path.chmod(0o644)
        with pytest.raises(AuditError):
            identity.load_identity_key()
        path.chmod(0o600)
    path.write_bytes(b"damaged")
    with pytest.raises(AuditError):
        identity.load_identity_key()
    assert path.read_bytes() == b"damaged"
    if os.name == "posix":
        link = tmp_path / "link"
        link.symlink_to(path)
        with patch.object(identity, "identity_path", return_value=link), pytest.raises(AuditError):
            identity.load_identity_key()


def test_an_intermediate_error_is_not_hidden_by_a_final_success():
    conn = Mock()

    def pages():
        conn.result = {"result": 4}
        yield {"type": "searchResEntry"}
        conn.result = {"result": 0}
        yield {"type": "searchResEntry"}

    conn.extend.standard.paged_search.return_value = pages()
    with pytest.raises(AuditError, match="Incomplete"):
        list(legacy.paged(conn, "test", "test", []))


@pytest.mark.parametrize(
    "controls",
    [
        None,
        {"1.2.840.113556.1.4.319": None},
        {"1.2.840.113556.1.4.319": {"value": {}}},
        {"1.2.840.113556.1.4.319": {"value": {"cookie": b"next"}}},
    ],
)
def test_unfinished_continuation_is_not_a_complete_export(controls):
    conn = Mock(result={"result": 0, "controls": controls})
    conn.extend.standard.paged_search.return_value = []
    with pytest.raises(AuditError, match="Incomplete"):
        list(legacy.paged(conn, "test", "test", []))


def test_two_completed_pages_with_final_empty_cookie():
    conn = Mock()

    def pages():
        for cookie in (b"next", b""):
            conn.result = {
                "result": 0,
                "controls": {"1.2.840.113556.1.4.319": {"value": {"cookie": cookie}}},
            }
            yield {"type": "searchResEntry"}

    conn.extend.standard.paged_search.return_value = pages()
    assert len(list(legacy.paged(conn, "test", "test", []))) == 2


def test_second_source_failure_prevents_all_requested_exports(tmp_path):
    audit = tmp_path / "audit.json"
    args = source_args(audit)
    args[args.index("directory.invalid")] = "first.invalid,second.invalid"
    graph_path = tmp_path / "graph.json"
    ldif = tmp_path / "objects.ldif"
    args.extend(["--out", str(graph_path), "--ldif", str(ldif)])
    with (
        patch.object(
            cli, "_collect_target", side_effect=[{}, AuditError("Incomplete source.")]
        ) as read,
        patch.object(cli, "build_payload") as serialize,
    ):
        assert cli.main(args) == 1
    assert read.call_count == 2
    serialize.assert_not_called()
    assert not any(file.exists() for file in (audit, graph_path, ldif))


def test_optional_policy_cleanup_on_both_paths():
    args = SimpleNamespace(user="test", ldif=None)
    scope = SimpleNamespace(objects=False, read_gpo=True)
    with (
        patch.object(legacy, "discover_contexts", return_value=("fixture", "cfg", "root")),
        patch.object(legacy, "collect_objects", return_value=([], "")),
        patch.object(legacy, "SmbPool") as pool,
        patch.object(legacy, "collect_gpo_scripts", return_value=[{"kind": "test"}]) as read,
    ):
        result = cli._collect_bound(args, None, scope, "fiction", "")
        assert result["gpo"] == [{"kind": "test", "domain": "fiction"}]
        read.side_effect = AuditError("incomplete")
        with pytest.raises(AuditError):
            cli._collect_bound(args, None, scope, "fiction", "")
        assert pool.return_value.close.call_count == 2


def test_archive_suffix_for_custom_filename(tmp_path):
    assert cli.zip_paths(tmp_path / "data.custom") == (
        tmp_path / "data.custom.zip",
        tmp_path / "data.custom-extension.zip",
    )
