"""Defensive checks on in-memory failure states. No directory or file server."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from adapters import legacy
from logondigest.exceptions import AuditError


def test_rejects_truncated_identifiers_and_handles_empty_records():
    assert not legacy.sid_to_str([])
    assert not legacy.sid_to_str(b"\1\1" + bytes(6))
    assert legacy.sid_to_str([b"\1\1" + bytes(6) + b"\1\0\0\0"]) == "S-1-0-1"
    assert not legacy.guid_to_str([])
    assert legacy.guid_to_str([bytes(16)]) == "00000000-0000-0000-0000-000000000000"
    assert legacy._one([]) == ""
    assert legacy.normalize_unc("fixture", "demo")[1] is False
    assert legacy.split_unc("")[1:] == ("", "")
    assert legacy.split_unc(r"\\demo.invalid\folder") == ("demo.invalid", "folder", "")


def test_context_must_be_confirmed_and_connections_closed():
    entry = {
        "defaultNamingContext": "DC=fiction,DC=invalid",
        "rootDomainNamingContext": "",
        "configurationNamingContext": "CN=Configuration,DC=fiction,DC=invalid",
    }
    with patch("ldap3.Connection") as factory:
        conn = factory.return_value
        conn.entries = [entry]
        conn.search.return_value = False
        assert legacy.discover_domain("directory.invalid") is None
        with pytest.raises(AuditError):
            legacy.discover_contexts(conn)
        conn.search.return_value = True
        assert legacy.discover_domain("directory.invalid") == "fiction.invalid"
        assert conn.unbind.call_count == 2
        assert legacy.discover_contexts(conn)[2] == "fiction.invalid"
        entry["configurationNamingContext"] = ""
        with pytest.raises(AuditError):
            legacy.discover_contexts(conn)
        assert legacy.ldap_bind("directory.invalid", "fixture", "") is conn
        assert factory.call_args.kwargs["raise_exceptions"] is True


def test_empty_metadata_and_opt_in_ldif():
    row = {"dn": "fixture", "attributes": {"objectSid": "placeholder", "profilePath": ["fiction"]}}
    with patch.object(legacy, "paged", return_value=[row]):
        assert legacy.load_attribute_map(None, "base") == {}
        assert legacy.load_rights_map(None, "base") == {}
        assert legacy.collect_objects(None, "base")[1] == ""
        assert "profilePath: fiction" in legacy.collect_objects(None, "base", include_ldif=True)[1]
    fixture = {
        "attributes": {
            "schemaIDGUID": bytes(16),
            "lDAPDisplayName": ["Test"],
            "rightsGuid": "fixture",
            "displayName": "demo",
        }
    }
    with patch.object(legacy, "paged", return_value=[fixture]):
        assert list(legacy.load_attribute_map(None, "CN=Configuration").values()) == ["test"]
        assert legacy.load_rights_map(None, "CN=Configuration") == {"fixture": "demo"}


FILE = r"\\fiction.invalid\fixture\file"


@pytest.mark.parametrize("data", [b"raw", "raw".encode("utf-16")])
def test_bounded_text_reads_and_encoding(data):
    pool = Mock()
    pool.conn.return_value.getFile.side_effect = lambda _share, _path, add: add(data)
    assert legacy.smb_read_text(pool, FILE, limit=len(data)) == "raw"
    with pytest.raises(AuditError):
        legacy.smb_read_text(pool, FILE, limit=len(data) - 1)
    with pytest.raises(AuditError):
        legacy.smb_read_text(pool, "invalid")
    pool.conn.return_value.getFile.side_effect = FileNotFoundError()
    assert legacy.smb_read_text(pool, FILE) is None


@pytest.mark.parametrize("error", [PermissionError("private"), TimeoutError(), ValueError()])
def test_policy_errors_do_not_switch_hosts_or_return_empty(error):
    pool = Mock()
    pool.conn.return_value.getFile.side_effect = error
    with pytest.raises(AuditError) as failure:
        legacy.smb_read_text(pool, FILE)
    assert "private" not in str(failure.value)
    pool.conn.assert_called_once_with("fiction.invalid")


def test_interrupted_read_is_not_a_missing_file():
    def interrupted(share, path, add):
        add(b"start")
        raise FileNotFoundError

    pool = Mock()
    pool.conn.return_value.getFile.side_effect = interrupted
    with pytest.raises(AuditError):
        legacy.smb_read_text(pool, FILE)


def test_absent_optional_policy_distinct_from_broken_reference():
    with (
        patch.object(legacy, "paged", return_value=[{"attributes": {}}]),
        pytest.raises(AuditError),
    ):
        legacy.collect_gpo_scripts(None, "base", None)
    entry = {"attributes": {"gPCFileSysPath": FILE}}
    with (
        patch.object(legacy, "paged", return_value=[entry]),
        patch.object(legacy, "smb_read_text", return_value=None),
    ):
        assert legacy.collect_gpo_scripts(None, "base", None) == []
    text = "[section]\n;comment\nunknown\nother=fixture\n0CmdLine=demo"
    assert legacy.parse_scripts_ini(text) == ["demo"]


def test_descriptor_parser_distinguishes_absent_empty_and_unsupported(monkeypatch):
    header = b"\1\0\4\0" + bytes(16)
    assert not legacy.dacl_present(b"short")
    assert legacy.dacl_present(header)
    sd = Mock()
    dacl = {"Data": [], "AceCount": 0}
    sd.__getitem__ = Mock(return_value=dacl)
    fake = SimpleNamespace(SR_SECURITY_DESCRIPTOR=lambda: sd)
    monkeypatch.setitem(sys.modules, "impacket.ldap.ldaptypes", fake)
    with pytest.raises(ValueError):
        legacy.parse_dacl(bytes(20))
    assert legacy.parse_dacl(header) == []
    dacl["AceCount"] = 1
    with pytest.raises(ValueError):
        legacy.parse_dacl(header)
    body = Mock(fields={})
    dacl["Data"] = [{"Ace": body, "AceType": 0}]
    with pytest.raises(ValueError):
        legacy.parse_dacl(header)
    body.fields = {"Sid": True}
    dacl["Data"][0]["AceFlags"] = 8
    assert legacy.parse_dacl(header) == []
    body.__getitem__ = Mock(side_effect={"Sid": Mock(), "Mask": {"Mask": 0}}.__getitem__)
    dacl["Data"][0]["AceFlags"] = 16
    assert legacy.parse_dacl(header)[0][-1] is True
    body.fields = {"Sid": True, "Mask": True, "Flags": 1, "ObjectType": bytes(16)}
    body.__getitem__.side_effect = {
        "Sid": Mock(),
        "Mask": {"Mask": 0},
        **{"Flags": 1, "ObjectType": bytes(16)},
    }.__getitem__
    dacl["Data"][0].update(AceType=6, AceFlags=2)
    _, allow, _, guid, inherited = legacy.parse_dacl(header)[0]
    assert not allow and not inherited and guid == "00000000-0000-0000-0000-000000000000"


def test_session_failure_closes_resources_and_redacts_messages(monkeypatch):
    conn = Mock()
    fake = SimpleNamespace(SMBConnection=Mock(return_value=conn))
    monkeypatch.setitem(sys.modules, "impacket.smbconnection", fake)
    pool = legacy.SmbPool({"user": "demo", "password": "", "domain": "fiction"})
    conn.login.side_effect = OSError("private")
    with pytest.raises(AuditError) as error:
        pool.conn("fiction.invalid")
    assert "private" not in str(error.value)
    conn.close.assert_called_once()
    conn.login.side_effect = None
    assert pool.conn("fiction.invalid") is pool.conn("fiction.invalid")
    conn.logoff.side_effect = OSError
    pool.close()
    assert conn.close.call_count == 2
    assert not pool.all and not pool.creds


def test_unreadable_descriptor_never_uses_an_external_program(monkeypatch):
    fake = SimpleNamespace(smb3=SimpleNamespace(SMB2_0_INFO_SECURITY=None))
    monkeypatch.setitem(sys.modules, "impacket", fake)
    pool = Mock()
    conn = pool.conn.return_value
    conn.getSMBServer.return_value.queryInfo.side_effect = PermissionError("private")
    assert legacy.read_file_aces(FILE, pool) == (None, "unreadable")
    conn.closeFile.assert_called_once()
    conn.disconnectTree.assert_called_once()
    pool.conn.assert_called_once_with("fiction.invalid")
    assert legacy.read_file_aces("invalid", pool)[0] is None
    pool.conn.side_effect = TimeoutError()
    assert legacy.read_file_aces(FILE, pool)[0] is None
    pool.conn.side_effect = ImportError()
    with pytest.raises(ImportError):
        legacy.read_file_aces(FILE, pool)


def test_empty_context_still_unbinds():
    with patch("ldap3.Connection") as factory:
        conn = factory.return_value
        conn.entries = []
        assert legacy.discover_domain("directory.invalid") is None
        conn.unbind.assert_called_once()


@pytest.mark.parametrize("code", [0xC0000034, 0xC000003A])
def test_specific_missing_status_only_applies_before_any_data(code):
    class Missing(Exception):
        def getErrorCode(self):
            return code

    pool = Mock()
    read = pool.conn.return_value.getFile
    read.side_effect = Missing()
    assert legacy.smb_read_text(pool, FILE) is None

    def interrupted(share, path, append):
        append(b"incomplete")
        raise Missing()

    read.side_effect = interrupted
    with pytest.raises(AuditError):
        legacy.smb_read_text(pool, FILE)


def test_fictional_policy_file_keeps_only_declared_references():
    entry = {"attributes": {"gPCFileSysPath": FILE, "displayName": "Example"}}
    contents = "0CmdLine=fixture.txt\n1CmdLine=" + FILE
    with (
        patch.object(legacy, "paged", return_value=[entry]),
        patch.object(legacy, "smb_read_text", side_effect=[contents, None, None, None]),
    ):
        result = legacy.collect_gpo_scripts(None, "fixture", None)
    assert len(result) == 2
    assert result[0]["unc"].startswith(FILE) and result[0]["unc"].endswith(r"\fixture.txt")
    assert result[1]["unc"] == FILE
    assert all(r["gpo_name"] == "Example" for r in result)


def test_file_review_releases_handles_on_success_parser_failure_and_exhaustion(monkeypatch):
    fake = SimpleNamespace(smb3=SimpleNamespace(SMB2_0_INFO_SECURITY=None))
    monkeypatch.setitem(sys.modules, "impacket", fake)
    pool = Mock()
    conn = pool.conn.return_value
    conn.getSMBServer.return_value.queryInfo.return_value = b"synthetic"
    with patch.object(legacy, "parse_dacl", return_value=[]) as parse:
        assert legacy.read_file_aces(FILE, pool) == ([], None)
        parse.assert_called_once_with(b"synthetic")
        parse.side_effect = ImportError
        with pytest.raises(ImportError):
            legacy.read_file_aces(FILE, pool)
        conn.openFile.side_effect = OSError("0xc00000ba")
        assert legacy.read_file_aces(FILE, pool) == (None, "unreadable")
    assert conn.closeFile.call_count == 2
    assert conn.disconnectTree.call_count == 3 and conn.openFile.call_count == 4
