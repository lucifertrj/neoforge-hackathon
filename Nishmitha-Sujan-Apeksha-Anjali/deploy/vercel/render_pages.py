"""Build the hosted reader's static images after Vite has emptied public/."""

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pypdfium2 as pdf

base = Path("data/citefold")


def render(paper):
    key = paper["paper_id"]
    out = base / "public/reader" / key
    out.mkdir(parents=True, exist_ok=True)
    with pdf.PdfDocument(base / "data" / (key + ".pdf")) as document:
        assert len(document) == paper["pages"]
        for i in range(len(document)):
            page = document[i]
            image = page.render(scale=1240 / page.get_width()).to_pil().convert("RGB")
            image.save(out / f"{i + 1}.webp", quality=82)
            page.close()
    return paper["pages"]


if __name__ == "__main__":
    papers, _ = json.loads((base / "data/search.json").read_bytes())
    with ProcessPoolExecutor(4) as pool:
        print(sum(pool.map(render, papers)), "pages rendered")
    (base / "public/reader/counts.json").write_text(json.dumps({p["paper_id"]: p["pages"] for p in papers}))
