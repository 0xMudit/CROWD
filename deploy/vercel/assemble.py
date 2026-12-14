"""Assemble a standalone Vercel staging directory without inheriting local secrets."""
import argparse
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def assemble(name: str):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("Choose a simple directory name")
    output = ROOT / "build" / name
    if output.resolve().parent != ROOT / "build":
        raise ValueError("Staging must be inside the repository build directory")
    manifest = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
    output.mkdir(parents=True, exist_ok=False)
    for dest, source in manifest.items():
        src = (ROOT / source).resolve()
        dst = (output / dest).resolve()
        if not src.is_relative_to(ROOT) or not dst.is_relative_to(output):
            raise ValueError(f"Invalid path in manifest for {dest}")
        if any(part.startswith(".env") or part in {".git", ".vercel", "build", "node_modules"}
               for part in Path(source).parts + Path(dest).parts):
            raise ValueError(f"Unexpected source or target for {dest}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    print(f"Copied {len(manifest)} files to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="practice-release", help="New directory inside build")
    assemble(parser.parse_args().name)
