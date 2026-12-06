from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

TITLES = {"blank": "Blank session", "melody-lowcut-100hz": "Melody / ReaEQ / 100 Hz low cut", "chords-long-reverb": "Chords / ReaVerbate / long reverb", "bass-threshold-minus15db": "Bass / ReaComp / threshold -15 dB", "bass-makeup-plus3db": "Bass / ReaComp / makeup +3 dB", "master-threshold-minus4-5db": "Master / ReaLimit / threshold -4.50 dB", "master-ceiling-minus1db": "Master / ReaLimit / ceiling -1.00 dB", "finished-session": "Complete session / ready to play"}

def _manifest_file(base: Path, value, label: str) -> Path:
    if not isinstance(value, str) or not value: raise ValueError(f"{label} must be a non-empty relative path")
    base = base.resolve(); raw = base / value
    if any(p.is_symlink() for p in (raw, *raw.parents) if p != base): raise ValueError(f"{label} must not traverse a symlink: {value}")
    cand = raw.resolve()
    if cand != base and base not in cand.parents: raise ValueError(f"{label} escapes {base}: {value}")
    if not cand.is_file(): raise FileNotFoundError(f"{label} is not a file: {cand}")
    return cand

def assemble(frames: Path, output: Path, font_path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    frames, output, font_path = Path(frames).expanduser().resolve(), Path(output).expanduser().resolve(), Path(font_path).expanduser()
    steps = frames.parent / "steps"
    entries = [json.loads(ln) for ln in (steps / "index.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    records = json.loads((frames / "index.json").read_text(encoding="utf-8"))
    if not records or not entries: raise ValueError("Cannot assemble showcase GIF from an empty capture manifest")
    if [r.get("file") for r in records] != [e.get("file") for e in entries]: raise RuntimeError("Capture every RPP in order before assembling the GIF")
    for rec, exp in zip(records, entries):
        if bad := next((k for k in ("label", "tracks", "items", "fx_track") if rec.get(k) != exp.get(k)), None): raise RuntimeError(f"Stale capture metadata for {rec.get('file')}: {bad} mismatch")
    tf = ImageFont.truetype(str(font_path), 27) if font_path.is_file() else ImageFont.load_default()
    cf = ImageFont.truetype(str(font_path), 18) if font_path.is_file() else ImageFont.load_default()
    images, durations = [], []
    for i, entry in enumerate(records):
        if hashlib.sha256(_manifest_file(steps, entry.get("file"), "capture project").read_bytes()).hexdigest() != entry["rpp_sha256"]: raise RuntimeError(f"Stale capture: {entry['file']}")
        image = _manifest_file(frames, entry.get("image"), "capture image")
        with Image.open(image) as ci:
            rgb = ci.convert("RGB")
            if entry.get("main_window"):
                if rgb.height <= 56 or rgb.width <= 0: raise ValueError(f"Capture image too small to crop title bar: {image} ({rgb.size})")
                rgb = rgb.crop((0, 56, rgb.width, rgb.height))
            rgb = ImageOps.contain(rgb, (1248, 776), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (1280, 900), "#171d24"); canvas.paste(rgb, ((1280 - rgb.width) // 2, 80 + (776 - rgb.height) // 2))
        if entry.get("fx_track") is not None:
            if not entry.get("fx_image"): raise RuntimeError("Recapture FX stages with the DAW context before assembling")
            with Image.open(_manifest_file(frames, entry["fx_image"], "FX capture image")) as fxi:
                fx_rgb = ImageOps.contain(fxi.convert("RGB"), (880, 550), Image.Resampling.LANCZOS); x, y = 1264 - fx_rgb.width, 842 - fx_rgb.height
                ImageDraw.Draw(canvas).rectangle((x - 3, y - 3, x + fx_rgb.width + 2, y + fx_rgb.height + 2), fill="#7ceac5"); canvas.paste(fx_rgb, (x, y))
        draw = ImageDraw.Draw(canvas); title = TITLES.get(entry["label"], entry["label"].replace("-", " ").capitalize())
        draw.text((24, 16), f"{i:02d} / {max(1, len(records) - 1):02d}   {title}", font=tf, fill="#7ceac5")
        draw.text((24, 52), f"{entry['tracks']} tracks  |  {entry['items']} items  |  {entry['file']}", font=cf, fill="#edf2f7")
        draw.text((24, 866), "Rea-Cli  |  Independently opened RPP snapshots  |  MIDI + built-in REAPER FX", font=cf, fill="#a5b1be")
        draw.rectangle((0, 896, round(1280 * (i + 1) / len(records)), 899), fill="#7ceac5")
        images.append(canvas.quantize(colors=256, method=Image.Quantize.MEDIANCUT)); durations.append(350)
    if len(durations) == 1: durations[0] = 900
    else: durations[0], durations[-1] = 900, 2250
    output.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(output, save_all=True, append_images=images[1:], duration=durations, loop=0, optimize=True, disposal=1)
    with Image.open(output) as res:
        assert res.n_frames == len(records) and res.size == (1280, 900)
        total = sum((res.seek(i), res.info["duration"])[1] for i in range(res.n_frames)); assert total == sum(durations)
    print(json.dumps({"gif": str(output), "frames": len(records), "seconds": total / 1000, "bytes": output.stat().st_size}))

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("frames", type=Path); p.add_argument("output", type=Path); p.add_argument("--font", type=Path, default=Path("/System/Library/Fonts/Supplemental/Arial.ttf"))
    a = p.parse_args(); assemble(a.frames, a.output, a.font)
