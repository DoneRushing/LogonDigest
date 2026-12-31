import json
import ssl
import urllib.error
from unittest.mock import Mock, patch

import ldap3
import pytest

from adapters import cli, graph, legacy, transport
from logondigest.config import Scope, check_dc, require_https
from logondigest.exceptions import AuditError


@pytest.mark.parametrize("value", ["ldap://host", "host:389", "a b", "https://host", "", "a@b"])
def test_dc_is_a_bare_host(value):
    with pytest.raises(AuditError):
        check_dc(value)


def test_verified_ldaps_by_default():
    server = transport.directory_server("directory.invalid")
    assert server.port == 636 and server.ssl
    assert server.tls.validate == ssl.CERT_REQUIRED
    assert server.allowed_referral_hosts == []
    check_dc("::1")


@pytest.mark.parametrize("discovery", [True, False])
@pytest.mark.parametrize("failure", [False, ssl.SSLError("test")])
def test_never_downgrade_on_refused_bind_or_tls_failure(discovery, failure):
    with patch.object(ldap3, "Connection") as factory:
        conn = factory.return_value
        conn.bind.side_effect = [failure]
        if discovery and failure is False:
            assert legacy.discover_domain("directory.invalid") is None
        else:
            with pytest.raises((AuditError, ssl.SSLError)):
                if discovery:
                    legacy.discover_domain("directory.invalid")
                else:
                    legacy.ldap_bind("directory.invalid", "test", "")
        factory.assert_called_once()
        server = factory.call_args.args[0]
        assert server.port == 636 and server.ssl
        assert factory.call_args.kwargs["auto_referrals"] is False
        conn.unbind.assert_called_once()


@pytest.mark.parametrize(
    "url",
    [
        "http://example.invalid",
        "https://",
        "https://u@h",
        "https://h:99999",
        "https://h/?token=0",
        "https://h#target",
        "https://h\\host",
        "https://h\n",
    ],
)
def test_only_https_origins(url):
    with pytest.raises(AuditError):
        require_https(url)


def test_https_validates_host_and_certificate_and_refuses_redirects():
    with patch("urllib.request.build_opener") as build:
        build.return_value.open.side_effect = ssl.SSLError("private response")
        assert transport.http("https://example.invalid") == (0, b"")
        redirect, handler = build.call_args.args
        assert handler._context.verify_mode == ssl.CERT_REQUIRED
        assert handler._context.check_hostname
        assert redirect.redirect_request() is None
        build.return_value.open.side_effect = urllib.error.HTTPError(
            "https://example.invalid",
            403,
            "private response",
            {},
            None,
        )
        assert transport.http("https://example.invalid") == (403, b"")


@pytest.mark.parametrize("removed", ["--exfil", "--listen"])
def test_retired_options_are_rejected(removed):
    with pytest.raises(SystemExit) as exc:
        cli.main([removed, "1"])
    assert exc.value.code == 2


@pytest.mark.parametrize(
    ("mode", "no_acl", "no_gpo", "file_reads", "gpo_reads"),
    [
        ("objects", False, False, False, False),
        ("all", True, False, False, False),
        ("paths", True, False, False, False),
        ("all", False, True, True, False),
        ("paths", False, False, True, True),
    ],
)
def test_network_scope(mode, no_acl, no_gpo, file_reads, gpo_reads):
    scope = Scope.from_flags(mode, no_acl=no_acl, no_gpo=no_gpo)
    assert (scope.read_acls, scope.read_gpo) == (file_reads, gpo_reads)


@pytest.mark.parametrize(
    "flags", [["--no-acl"], ["--mode", "paths", "--no-acl"], ["--mode", "objects"]]
)
def test_scope_blocks_both_smb_branches(tmp_path, monkeypatch, flags):
    out = tmp_path / "test.json"
    forbidden = Mock(side_effect=AssertionError("unexpected SMB call"))
    for module, name in [
        (legacy, "collect_gpo_scripts"),
        (legacy, "SmbPool"),
        (graph, "SmbPool"),
        (graph, "read_file_aces"),
    ]:
        monkeypatch.setattr(module, name, forbidden)
    conn = Mock()
    monkeypatch.setattr(legacy, "ldap_bind", Mock(return_value=conn))
    monkeypatch.setattr(legacy, "discover_contexts", Mock(return_value=("base", "cfg", "demo")))
    monkeypatch.setattr(legacy, "load_attribute_map", Mock(return_value={}))
    monkeypatch.setattr(legacy, "load_rights_map", Mock(return_value={}))
    item = {"sid": "synthetic", "paths": {"homeDirectory": r"\\example.invalid\test"}}
    monkeypatch.setattr(legacy, "collect_objects", Mock(return_value=([item], "")))
    assert (
        cli.main(
            [
                "--dc",
                "directory.invalid",
                "--domain",
                "demo",
                "-u",
                "demo",
                "--out",
                str(out),
                *flags,
            ]
        )
        == 0
    )
    forbidden.assert_not_called()
    conn.unbind.assert_called_once()
    nodes = json.loads(out.read_text())["graph"]["nodes"]
    assert bool(nodes) == ("objects" not in flags)
