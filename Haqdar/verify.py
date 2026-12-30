"""Checks each claim against the retrieved text."""
import re

def clean(t): return " ".join(re.findall(r"\w+", str(t).lower()))

def supported(claim, chunks):
    """A claim is kept only if its quoted proof really appears in the source it names."""
    try: n = int(claim["source"])
    except (KeyError, TypeError, ValueError): return False
    quote = clean(claim.get("quote", ""))
    return 1 <= n <= len(chunks) and len(quote.split()) >= 3 and quote in clean(chunks[n - 1]["text"])

def check(reply, chunks):
    claims = reply.get("claims") or []
    kept = [c for c in claims if supported(c, chunks)]
    return kept, len(claims) - len(kept)
