"""Split Markdown pages by heading, keeping title, heading path and URL."""
import re
from pathlib import Path

BASE_URL = "https://handbook.gitlab.com/"


def slugify(heading):
    return re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")


def page_url(relative_path):
    parts = list(Path(relative_path).with_suffix("").parts)
    if parts and parts[-1] in ("_index", "index"):
        parts.pop()
    return BASE_URL + "".join(f"{p}/" for p in parts)


def parse_front_matter(text):
    match = re.match(r"\A---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not match:
        return None, text
    title = re.search(r"^title:\s*[\"']?(.*?)[\"']?\s*$", match.group(1), re.M)
    return (title.group(1) if title else None), text[match.end():]


def break_long(text, limit):
    """Split on paragraph boundaries; cut any paragraph longer than limit."""
    pieces, current = [], ""
    for para in text.split("\n\n"):
        while len(para) > limit:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(para[:limit])
            para = para[limit:]
        if current and len(current) + len(para) + 2 > limit:
            pieces.append(current)
            current = ""
        current = f"{current}\n\n{para}" if current else para
    if current.strip():
        pieces.append(current)
    return pieces


def split_page(text, relative_path, max_chars=1500):
    title, body = parse_front_matter(text)
    title = title or Path(relative_path).stem
    url = page_url(relative_path)
    chunks, stack, lines, in_code = [], [], [], False

    def flush():
        content = "\n".join(lines).strip()
        lines.clear()
        if not content:
            return
        anchor = f"#{slugify(stack[-1][1])}" if stack else ""
        for piece in break_long(content, max_chars):
            chunks.append({
                "title": title,
                "heading_path": " > ".join(h for _, h in stack),
                "url": url + anchor,
                "text": piece.strip(),
            })

    for line in body.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_code = not in_code
        heading = None if in_code else re.match(r"^(#{1,6})\s+(.*?)\s*#*$", line)
        if heading:
            flush()
            level = len(heading.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading.group(2)))
        else:
            lines.append(line)
    flush()
    return chunks
