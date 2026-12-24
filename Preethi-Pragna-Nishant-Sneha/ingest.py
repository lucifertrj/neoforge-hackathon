"""Collects scheme pages and splits them into chunks."""
import json, random, re
from pathlib import Path

DATA = Path("data"); SCHEMES = DATA / "schemes.json"
REPO = "smartduketech/indian-government-schemes-2025"   # scheme text taken from myscheme.gov.in
TOTAL = 80
SECTIONS = [("About", "description"), ("Benefits", "benefits"), ("Eligibility", "eligibility_text"),
            ("Documents", "documents_required"), ("How to apply", "application_process")]

def load_questions():
    return json.loads(Path("questions.json").read_text(encoding="utf-8"))

def is_central(state):
    return bool(re.search(r"central|all|india|^nan$|^none$|^$", str(state).strip().lower()))

def collect():
    import pandas as pd
    from huggingface_hub import HfApi, hf_hub_download
    files = [f for f in HfApi().list_repo_files(REPO, repo_type="dataset") if f.lower().endswith(".csv")]
    print("Data files:", files)
    df = pd.read_csv(hf_hub_download(REPO, files[0], repo_type="dataset")).fillna("")
    print("Schemes in dataset:", len(df))
    rows = [r for r in df.to_dict("records")
            if is_central(r.get("state", "")) or "karnataka" in str(r.get("state", "")).lower()]
    chosen, used = {}, []
    for q in load_questions()["answerable"]:
        hits = [r for r in rows if re.search(q["scheme"], str(r["name"]), re.I)]
        if not hits:
            print("  not in dataset, question dropped:", q["scheme"]); continue
        hit = min(hits, key=lambda r: len(str(r["name"])))      # closest to the plain scheme name
        chosen[hit["slug"]] = hit
        used.append({"question": q["question"], "expected": hit["slug"], "name": hit["name"]})
    rest = [r for r in rows if r["slug"] not in chosen]
    random.Random(7).shuffle(rest)
    rest.sort(key=lambda r: "karnataka" not in str(r["state"]).lower())
    kar, cen = [r for r in rest if "karnataka" in str(r["state"]).lower()], [r for r in rest if "karnataka" not in str(r["state"]).lower()]
    need = max(0, TOTAL - len(chosen))
    for r in kar[:need // 2] + cen[:need - len(kar[:need // 2])]:
        chosen[r["slug"]] = r
    out = [{"id": r["slug"], "name": r["name"],
            "level": "Karnataka" if "karnataka" in str(r["state"]).lower() else "Central",
            "link": r.get("official_url") or f"https://www.myscheme.gov.in/schemes/{r['slug']}",
            "sections": {t: str(r.get(c, "")) for t, c in SECTIONS if str(r.get(c, "")).strip()}}
           for r in chosen.values()]
    DATA.mkdir(exist_ok=True)
    SCHEMES.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    random.Random(7).shuffle(used)
    half = len(used) // 2
    (DATA / "split.json").write_text(json.dumps({"tune": used[:half], "test": used[half:],
        "refuse": load_questions()["unanswerable"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(out)} schemes ({sum(s['level']=='Karnataka' for s in out)} Karnataka); "
          f"{half} tuning and {len(used)-half} test questions")

def split_text(text, size):
    """Splits text into pieces of at most `size` words."""
    w = text.split()
    return [" ".join(w[i:i + size]) for i in range(0, len(w), size)]

def make_chunks(schemes, size):
    return [{"scheme": s["id"], "name": s["name"], "level": s["level"], "section": sec, "link": s["link"],
             "text": f"{s['name']} - {sec}: {piece}"}
            for s in schemes for sec, text in s["sections"].items() for piece in split_text(text, size)]

if __name__ == "__main__":
    collect()
