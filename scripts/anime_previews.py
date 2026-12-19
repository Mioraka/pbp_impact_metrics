"""Reconcile anime previews without modifying original art."""
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageOps


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(root):
    sources = sorted((root / "anime").glob("*.png"))
    if not sources:
        raise RuntimeError("No anime PNGs found. Check checkout paths.")
    out = root / "anime_512"
    out.mkdir(exist_ok=True)
    manifest = out / "manifest.json"
    old = json.loads(manifest.read_text()) if manifest.exists() else {}
    current = {}
    count = 0
    for src in sources:
        dst = out / (src.stem + ".webp")
        record = old.get(src.stem, {})
        sha = digest(src)
        if (record.get("source_sha256") == sha and dst.exists()
                and record.get("webp_sha256") == digest(dst)):
            current[src.stem] = record
            continue
        with Image.open(src) as image:
            scaled = ImageOps.pad(image.convert("RGBA"), (512, 512),
                                  method=Image.Resampling.LANCZOS,
                                  color=(0, 0, 0, 0))
            scaled.save(dst, quality=92, method=6)
        with Image.open(dst) as check:
            check.load()
            if (check.format != "WEBP" or check.size != (512, 512)
                    or check.convert("RGBA").getchannel("A").tobytes()
                    != scaled.getchannel("A").tobytes()):
                raise ValueError(f"Invalid preview: {dst}")
        current[src.stem] = {"source_sha256": sha, "webp_sha256": digest(dst)}
        count += 1
    for path in out.glob("*.webp"):
        if path.stem not in current:
            path.unlink()
    manifest.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n")
    print(f"{len(current)} portraits, {count} generated")


if __name__ == "__main__":
    build(Path(__file__).resolve().parents[1] / "assets/portraits")
