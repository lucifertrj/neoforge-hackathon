import argparse
from pathlib import Path

from . import config, llm, store
from .splitter import split_page

CONTEXT_PROMPT = "Describe in one or two sentences what this handbook page covers. Reply with the description only."


def load_chunks(root, folders=None, contextual=False):
    root = Path(root)
    chunks = []
    for folder in folders or ["."]:
        for path in sorted((root / folder).rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            page = split_page(text, path.relative_to(root), config.CHUNK_CHARS)
            if contextual and page:
                summary = llm.complete(CONTEXT_PROMPT, text[:8000], 200)
                for chunk in page:
                    chunk["context"] = summary
            chunks.extend(page)
    return chunks


def main():
    parser = argparse.ArgumentParser(description="Index handbook Markdown files.")
    parser.add_argument("root", help="the 'content' folder of the handbook, or sample_handbook")
    parser.add_argument("--folders", nargs="*", help="subfolders of root to index")
    parser.add_argument("--contextual", action="store_true", help="add LLM page descriptions")
    args = parser.parse_args()
    chunks = load_chunks(args.root, args.folders, args.contextual)
    if not chunks:
        parser.error("no Markdown text found; check the path and folders")
    store.build(chunks)
    print(f"Indexed {len(chunks)} chunks.")


if __name__ == "__main__":
    main()
