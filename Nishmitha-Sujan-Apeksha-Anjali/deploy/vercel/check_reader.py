"""Run from the repository root after staging the hosted build."""

import json
import sys
from pathlib import Path

from PIL import Image

base = Path("data/citefold").resolve()
sys.path.insert(0, str(base))
from api.index import render  # noqa: E402

papers, texts = json.loads((base / "data/search.json").read_bytes())
reader = base / "public/reader"
counts = json.loads((reader / "counts.json").read_bytes())
assert counts == {p["paper_id"]: p["pages"] for p in papers}
for key, count in counts.items():
    for n in range(1, count + 1):
        with Image.open(reader / key / f"{n}.webp") as img:
            assert img.width >= 1240
            img.load()
    quote = texts[key][2][50:170]
    original = render(key, 3, quote)
    match = render(key, 3, quote, marks_only=True)
    assert match == {"page": original.page, "marks": original.marks}, key
print(len(counts), "papers checked,", sum(counts.values()), "pages decoded")
