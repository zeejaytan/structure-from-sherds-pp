"""Package an existing review as one offline HTML file."""

import json
from pathlib import Path


def page(data, gallery):
    assets = Path(__file__).parent / "review"
    template = (assets / "index.html").read_text(encoding="utf-8")
    # No untrusted string becomes script, markup, a path or a fetched URL.
    payload = json.dumps(dict(record=data, gallery=gallery), ensure_ascii=True,
                         allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    styles = (assets/"style.css").read_text(encoding="utf-8")
    flow = ""
    if data.get("flow"):
        styles += "\n" + (assets/"flow.css").read_text(encoding="utf-8")
        flow = (assets/"flow.js").read_text(encoding="utf-8")
    return (template.replace("/*STYLES*/", styles)
            .replace("/*FLOW_SCRIPT*/", flow)
            .replace("/*SCRIPT*/", (assets/"app.js").read_text(encoding="utf-8"))
            .replace("/*SECTION_SCRIPT*/", (assets/"section.js").read_text(encoding="utf-8"))
            .replace("/*JOIN_SCRIPT*/", (assets/"joins.js").read_text(encoding="utf-8"))
            .replace("/*SHEET_SCRIPT*/", (assets/"sheet.js").read_text(encoding="utf-8"))
            .replace("/*COMPARISON_SCRIPT*/", (assets/"comparison.js").read_text(encoding="utf-8"))
            .replace("/*PAYLOAD*/", payload))
