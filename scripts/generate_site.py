#!/usr/bin/env python3
"""Generate the tiny static package-search site data (docs/packages.json)."""
from __future__ import annotations

import json
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_desc(text: str) -> dict[str, str]:
    fields: dict[str, list[str]] = {}
    key: str | None = None
    for line in text.splitlines():
        if len(line) >= 2 and line.startswith("%") and line.endswith("%"):
            key = line[1:-1]
            fields[key] = []
        elif key is not None and line != "":
            fields[key].append(line)
    return {k: "\n".join(v).strip() for k, v in fields.items()}


def read_db(path: Path, repo: str) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    if not path.exists():
        return entries
    with tarfile.open(path, "r:*") as tf:
        for member in tf.getmembers():
            if not member.isfile() or not member.name.endswith("/desc"):
                continue
            fh = tf.extractfile(member)
            if fh is None:
                continue
            fields = parse_desc(fh.read().decode("utf-8", errors="replace"))
            name = fields.get("NAME", "").strip()
            if not name:
                continue
            entries.append({
                "name": name,
                "version": fields.get("VERSION", "").strip(),
                "desc": fields.get("DESC", "").strip(),
                "repo": repo,
                "size": int(fields.get("CSIZE", "0") or 0),
            })
    return entries


def generate_site(root: Path = ROOT) -> Path:
    release = root / "repo" / "release"
    release_extra = root / "repo" / "release-extra"
    release_extra2 = root / "repo" / "release-extra2"
    release_multilib = root / "repo" / "release-multilib"
    packages = (
        read_db(release / "vimusl.db", "vimusl")
        + read_db(release_extra / "vimusl-extra.db", "v1-extra")
        + read_db(release_extra2 / "vimusl-extra2.db", "v1-extra2")
        + read_db(release_multilib / "vimusl-multilib.db", "v1-multilib")
    )
    packages.sort(key=lambda p: str(p["name"]).lower())
    counts = {
        "total": len(packages),
        "core": sum(1 for p in packages if p["repo"] == "vimusl"),
        "extra": sum(1 for p in packages if p["repo"] == "v1-extra"),
        "extra2": sum(1 for p in packages if p["repo"] == "v1-extra2"),
        "multilib": sum(1 for p in packages if p["repo"] == "v1-multilib"),
    }
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    out = docs / "packages.json"
    data = {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "counts": counts,
        "packages": packages,
    }
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"site: wrote {out.relative_to(root)} ({counts['total']} packages: "
          f"{counts['core']} vimusl + {counts['extra']} v1-extra + "
          f"{counts['extra2']} v1-extra2 + {counts['multilib']} v1-multilib)", flush=True)
    return out


if __name__ == "__main__":
    generate_site()
