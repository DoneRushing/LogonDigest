"""Assertions shared by the inline, paginated and comparison report tests."""

import base64
import hashlib
import re
from importlib.resources import files

import pytest


@pytest.fixture
def assert_offline():
    shipped = files("logondigest.reporting").joinpath("controls.js").read_text(encoding="utf-8")
    sha = base64.b64encode(hashlib.sha256(shipped.encode("utf-8")).digest()).decode("ascii")

    def check(html):
        assert len(re.findall(r"<script\b", html, re.I)) == 1
        assert html.lower().count("</script>") == 1
        assert f"<script>{shipped}</script>" in html
        policy = (
            "default-src 'none'; style-src 'unsafe-inline'; "
            f"script-src 'sha256-{sha}'; base-uri 'none'; form-action 'none'"
        )
        assert f'content="{policy}"' in html
        assert not re.search(r"<iframe|<[\w-]+\s+[^>]*\bsrc=|@import|url\(", html, re.I)
        assert not re.search(r"fetch\(|XMLHttpRequest|sendBeacon|innerHTML|eval\(", shipped)

    return check
