"""Generate the first-page previews after building the hosted frontend."""

import json
from pathlib import Path

import pypdfium2 as pdf

base = Path("data/citefold")
papers, _ = json.loads((base / "data/search.json").read_bytes())
out = base / "public/covers"
out.mkdir(exist_ok=True)
for paper in papers:
    key = paper["paper_id"]
    with pdf.PdfDocument(base / "data" / (key + ".pdf")) as document:
        page = document[0]
        image = page.render(scale=600 / page.get_width()).to_pil().convert("RGB")
        image.save(out / (key + ".webp"), quality=82)
