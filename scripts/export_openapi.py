"""Write the API description (OpenAPI, the same document as /openapi.json) to a file.

CI runs it on every push and keeps the file as a build artifact (R5). It never connects to
a database: building the description only needs the routes and the models.

Usage (from the repo root):  uv run python -m scripts.export_openapi [path]   (default: openapi.json)
"""

import json
import sys
from pathlib import Path

from app.main import app


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("openapi.json")
    path.write_text(
        json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
