"""For each synonym, how many of the hybrid top 10 have the added word in their name or class,
without and with the synonym. Uses no relevance labels."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.engine import SearchEngine
from furniture_search.synonyms import load_synonyms

eng = SearchEngine()
names = eng.products.product_name.str.lower().tolist()


def matches(query, word, on):
    stem = re.compile(rf"\b{re.escape(word.removesuffix('s'))}")
    rows = [i for i, _ in eng.search(query, "hybrid", 10, synonyms=on)]
    return sum(bool(stem.search(names[i] + " | " + " | ".join(eng.classes[i]).lower())) for i in rows), rows


print(f"{'search':38}{'word added':14}{'before':>7}{'after':>7}")
for query, word in [*load_synonyms().items(), ("small couch for a reading corner", "loveseat")]:
    (before, _), (after, rows) = matches(query, word, False), matches(query, word, True)
    print(f"{query:38}{word:14}{before:7}{after:7}", flush=True)
for i in rows:
    print("  ", names[i])
eng.dense.close()
