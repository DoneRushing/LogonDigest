import json
from pathlib import Path

from logondigest.demo import demo
from logondigest.reporting.html import render

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def test_html_is_reproducible():
    assert (EXAMPLES / "report.html").read_text(encoding="utf-8") == render(demo())
    assert (EXAMPLES / "report-fr.html").read_text(encoding="utf-8") == render(demo("fr"), "fr")


def test_ui_fixture_is_consistent():
    graph = json.loads((EXAMPLES / "graph-view.json").read_text(encoding="utf-8"))
    nodes, edges = graph["nodes"], graph["edges"]
    assert len(nodes) == 7
    assert len(edges) == 6
    demo_labels = {item.label for item in demo().items}
    for edge in edges:
        assert edge["kind"] == "LogonPath_UsedBy"
        assert edge["data"]["evidence"] == "declared_reference"
        assert nodes[edge["source"]]["label"] in demo_labels
        assert nodes[edge["target"]]["kind"] == "User"
