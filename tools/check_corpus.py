import argparse, hashlib, json, statistics, time, tracemalloc
from pathlib import Path
from reaper_parser import parse

def main():
    p = argparse.ArgumentParser(); p.add_argument("corpus", type=Path); p.add_argument("--output", type=Path, required=True); a = p.parse_args()
    paths = sorted(f for f in a.corpus.rglob("*") if f.suffix.lower() in {".rpp", ".rpp-bak"})
    result, values = {"files": len(paths), "roundtrip": 0, "assembled_roundtrip": 0, "failures": [], "timings_seconds": {}}, {k: [] for k in ["parse", "traverse", "lookup", "patch", "serialize"]}
    tracemalloc.start()
    for path in paths:
        try:
            raw, s0 = path.read_bytes(), time.perf_counter(); doc = parse(path); values["parse"].append(time.perf_counter() - s0)
            result["roundtrip"] += doc.text().encode("utf8", "surrogateescape") == raw; doc.touch(); result["assembled_roundtrip"] += doc.text().encode("utf8", "surrogateescape") == raw
            s0 = time.perf_counter()
            for tr in doc.project.tracks:
                list(tr.fields())
                for it in tr.items: list(it.fields()); [list(tk.fields()) for tk in it.takes]
            values["traverse"].append(time.perf_counter() - s0); s0 = time.perf_counter()
            for tr in doc.project.tracks:
                for _ in range(10): _ = tr.name
            values["lookup"].append(time.perf_counter() - s0); s0 = time.perf_counter()
            if doc.project.tracks: doc.project.tracks[0].name = "Corpus probe"
            values["patch"].append(time.perf_counter() - s0); s0 = time.perf_counter(); parse(doc.text()); values["serialize"].append(time.perf_counter() - s0)
        except Exception as e: result["failures"].append({"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "error": str(e)})
    result["peak_bytes"] = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
    result["timings_seconds"] = {k: {"sum": sum(v), "median": statistics.median(v) if v else None} for k, v in values.items()}
    result["note"] = "Local related corpus, one instrumented pass; serialize includes reparse. Not a comparative speed claim."
    a.output.parent.mkdir(parents=True, exist_ok=True); a.output.write_text(json.dumps(result, indent=2) + "\n"); print(json.dumps(result, indent=2))
    if result["failures"] or result["roundtrip"] != len(paths) or result["assembled_roundtrip"] != len(paths): raise SystemExit(1)

if __name__ == "__main__": main()
