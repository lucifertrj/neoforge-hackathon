"""Scores the system on the test questions, before and after tuning."""
import json, os, time
from pathlib import Path
from answer import ask, MODEL
from search import get_index, score
from verify import check

def main():
    qs = json.loads(Path("data/split.json").read_text(encoding="utf-8"))
    tuned = json.loads(Path("results/tuning.json").read_text())
    runs = {"After tuning": tuned["methods"][tuned["best_method"]]["params"], "Before tuning": tuned["start"]}
    score(qs["test"][:1], **tuned["start"])
    res = {n: {"settings": p, "retrieval": score(qs["test"], **p)} for n, p in runs.items()}
    log_file = Path("results/answers.json")
    log = json.loads(log_file.read_text(encoding="utf-8")) if log_file.exists() else {}
    mix = [x for i in range(max(len(qs["test"]), len(qs["refuse"]))) for x in
           ([(qs["test"][i]["question"], True)] if i < len(qs["test"]) else []) + ([(qs["refuse"][i], False)] if i < len(qs["refuse"]) else [])]
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        print("GEMINI_API_KEY is not set: only retrieval is scored.")
    else:
        try:
            for name, p in runs.items():
                for i, (q, ok) in enumerate(mix, 1):
                    key = json.dumps([p, q], sort_keys=True)
                    if key in log: continue
                    chunks = get_index(p["size"]).search(q, p["k"], p["w"])
                    reply, tok, sec = ask(q, chunks)
                    kept, dropped = check(reply, chunks)
                    log[key] = {"run": name, "question": q, "answerable": ok, "kept": kept, "dropped": dropped, "tokens": tok, "time": sec}
                    log_file.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
                    print(f"  {name} {i}/{len(mix)}", flush=True); time.sleep(4)
        except Exception as e:
            print("Gemini stopped:", str(e)[:200], "\nRun again to continue; scores below use the finished questions.")
    print(f"\nEVALUATION on {len(qs['test'])} answerable and {len(qs['refuse'])} unanswerable questions")
    for name in ("Before tuning", "After tuning"):
        r = res[name]; m = r["retrieval"]; a = [x for x in log.values() if x["run"] == name]
        print(f"\n{name}: {r['settings']}\n  Recall@k:         {m['hits']}/{m['n']} ({m['recall']:.0%})\n  Search time:      {m['time']*1000:.1f} ms\n  Context tokens:   {m['tokens']:.0f}")
        if a:
            kept, drop = sum(len(x["kept"]) for x in a), sum(x["dropped"] for x in a)
            ref = [x for x in a if not x["answerable"]]; ans = [x for x in a if x["answerable"]]
            r["answers"] = dict(done=len(a), kept=kept, dropped=drop, refused=sum(not x["kept"] for x in ref), refuse_n=len(ref),
                answered=sum(bool(x["kept"]) for x in ans), answer_n=len(ans), time=sum(x["time"] for x in a)/len(a), tokens=sum(x["tokens"] for x in a)/len(a))
            z = r["answers"]
            print(f"  Claims supported: {kept}/{kept+drop}\n  Refused correctly:{z['refused']:>3}/{z['refuse_n']}\n  Answered:         {z['answered']}/{z['answer_n']}\n  Response time:    {z['time']:.1f} s\n  Total tokens:     {z['tokens']:.0f}   (model {MODEL}, {len(a)} questions done)")
    Path("results/evaluation.json").write_text(json.dumps(res, indent=1))

if __name__ == "__main__": main()
