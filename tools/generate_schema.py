from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
encode = lambda v: json.dumps(v, ensure_ascii=False, indent=2) + "\n"

def products(root=ROOT) -> dict[Path, str]:
    src = root / "schema/rpp/spec.json"; data, digest = json.loads(src.read_text(encoding="utf-8")), hashlib.sha256(src.read_bytes()).hexdigest()
    keys, ids = {}, set()
    for e in data["entries"]:
        if e["id"] in ids: raise ValueError("Duplicate entry: " + e["id"])
        ids.add(e["id"]); pos = set()
        for f in e["fields"]:
            if f["index"] is not None:
                if f["index"] < 1 or f["index"] in pos: raise ValueError("Invalid field index: " + f["id"])
                pos.add(f["index"])
            if f["semantic_status"] == "confirmed" and not f["evidence"]: raise ValueError("Missing evidence: " + f["id"])
        keys[e["context"] + ":" + e["name"]] = e
    sections = [{**sec, "entries": [{"name": e["name"], "description": e.get("description", ""), "isChunk": e["is_chunk"], "tags": e["tags"], "sourceFile": e.get("sourceFile", ""), "fields": [{"label": f["label"], "description": f["description"], "type": f["type"], "subFields": f.get("enum_candidates") or [], "tags": [f["semantic_status"]]} for f in e["fields"]]} for e in data["entries"] if e["section"] == sec["id"]]} for sec in data["sections"]]
    meta = {"schema_version": data["schema_version"], "schema_sha256": digest, "source": "ReaperDoc @ " + data["source_commit"], "source_file_base": data["source_file_base"], "source_file_note": data["source_file_note"], "index_base": 1, "key_count": len(keys), "section_count": len(sections)}
    runtime = {"meta": meta, "keys": keys, "sections": [{"id": s["id"], "entry_count": len(s["entries"])} for s in sections]}
    fields = [f for e in data["entries"] for f in e["fields"]]
    cov = {"meta": meta, "field_records": len(fields), "confirmed_semantics": sum(f["semantic_status"] == "confirmed" for f in fields), "documented_semantics": sum(f["semantic_status"] == "documented" for f in fields), "unknown_semantics": sum(f["semantic_status"] == "unknown" for f in fields), "typed_read": "generic field access for individually indexed fields; ranges remain raw", "parser_write_verified": sum(f["write_status"] == "verified" for f in fields), "note": "Entry count includes groups, aliases and chunks; not a format coverage percentage."}
    doc_payload = encode({"meta": meta, "sections": sections, "structure": data["structure"]})
    outputs = {root / "schema/rpp/generated/runtime.json": encode(runtime), root / "schema/rpp/generated/docdata.json": doc_payload, root / "schema/rpp/generated/coverage.json": encode(cov)}
    for t in [root / "packages/reaper-parser/src/reaper_parser/data/rpp_schema.json", root / ("packages/reacli/src/rac/data/knowledge/rpp_schema.json" if (root / "packages/reacli").exists() else "src/rac/data/knowledge/rpp_schema.json")]:
        if t.parent.exists(): outputs[t] = encode(runtime)
    if (root / "apps/reaperdoc").exists(): outputs[root / "apps/reaperdoc/generated.json"] = doc_payload
    return outputs

def main() -> None:
    p = argparse.ArgumentParser(); p.add_argument("--check", action="store_true"); a = p.parse_args(); stale = []
    for path, text in products().items():
        if a.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text: stale.append(str(path.relative_to(ROOT)))
        else: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text, encoding="utf-8")
    if stale: raise SystemExit("Stale generated files: " + ", ".join(stale))
    print("Schema consumers match" if a.check else "Schema consumers generated")

if __name__ == "__main__": main()
