"""Write the API's OpenAPI document to a file (default: ../web/openapi.json) — the single source for the typed web client.

Usage (from apps/api, venv active):  python scripts/export_openapi.py [output-path]
Needs no database: it only builds the FastAPI app object.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from agentforge.main import create_app


def main() -> None:
    target = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[2] / "web" / "openapi.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    schema = create_app().openapi()
    target.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {target} ({len(schema['paths'])} paths)")  # noqa: T201 - CLI output


if __name__ == "__main__":
    main()
