#!/usr/bin/env python3
"""Split the full repository build into the main and extra release stores.

GitHub allows at most 1000 assets per release.  build_repo.py produces a full
staging tree; this script splits it according to [release_extra].packages in
build.toml, writes separate pacman databases, and creates:

  repo/x86_64/        all packages + vimusl.db + vimusl-extra.db (local use)
  repo/release/       v1 release staging (vimusl.db/files + SHA256SUMS)
  repo/release-extra/ v1-extra release staging (vimusl-extra.db/files + SHA256SUMS)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG_RE = re.compile(r"^(.*)-[^-]+-[^-]+-(?:x86_64|any)\.pkg\.tar\.zst$")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str]) -> None:
    print(f"+ {Path(cmd[0]).name} {Path(cmd[3]).name if len(cmd) > 3 else ''} ({len(cmd) - 4} packages)", flush=True)
    subprocess.run(cmd, check=True)


def make_db(tmp: Path, dbname: str, packages: list[Path]) -> tuple[Path, Path]:
    dbfile = tmp / f"{dbname}.db.tar.gz"
    run(["repo-add", "--quiet", str(dbfile), *[str(p) for p in sorted(packages)]])
    return dbfile, tmp / f"{dbname}.files.tar.gz"


def copy_asset(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def write_sums(directory: Path) -> None:
    files = sorted(p.name for p in directory.iterdir()
                   if p.is_file() and p.name != "SHA256SUMS")
    lines = [f"{sha256(directory / name)}  {name}" for name in files]
    (directory / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def main() -> int:
    cfg = tomllib.loads((ROOT / "build.toml").read_text())
    closure_path = ROOT / "build" / "closure.json"
    closure = json.loads(closure_path.read_text()) if closure_path.exists() else {}
    extra_roots = set(closure.get("extra_only", []))
    extra_custom = set(cfg.get("extra_packages", {}).get("custom", []))
    extra_names = (set(cfg.get("release_extra", {}).get("packages", []))
                   | extra_roots | extra_custom)
    repo = ROOT / "repo" / "x86_64"
    full = ROOT / "repo" / "release"

    all_packages: dict[str, Path] = {}
    for p in sorted(full.glob("*.pkg.tar.zst")):
        m = PKG_RE.match(p.name)
        if not m:
            raise RuntimeError(f"cannot parse package filename {p.name}")
        all_packages[m.group(1)] = p
    missing = sorted(extra_names - set(all_packages))
    if missing:
        raise RuntimeError(f"release_extra packages missing from build: {missing}")

    primary = {n: p for n, p in all_packages.items() if n not in extra_names}
    extra = {n: p for n, p in all_packages.items() if n in extra_names}
    if len(primary) > 997:
        raise RuntimeError(f"primary release has {len(primary)} packages (max 997 so db/files/SHA fit in 1000 assets)")
    if len(extra) > 997:
        raise RuntimeError(f"extra release has {len(extra)} packages (max 997 so db/files/SHA fit in 1000 assets)")

    with tempfile.TemporaryDirectory(prefix="vimusl-split-") as tmp_s:
        tmp = Path(tmp_s)
        primary_db, primary_files = make_db(tmp, "vimusl", list(primary.values()))
        extra_db, extra_files = make_db(tmp, "vimusl-extra", list(extra.values()))

        # Keep repo/x86_64 as a complete local copy with both databases.
        for old in repo.glob("*.pkg.tar.zst"):
            if old.name not in {p.name for p in all_packages.values()}:
                old.unlink()
        for p in all_packages.values():
            copy_asset(p, repo / p.name)
        for old in ("vimusl.db", "vimusl.files", "vimusl.db.tar.gz", "vimusl.files.tar.gz",
                    "vimusl-extra.db", "vimusl-extra.files",
                    "vimusl-extra.db.tar.gz", "vimusl-extra.files.tar.gz"):
            target = repo / old
            if target.exists() or target.is_symlink():
                target.unlink()
        copy_asset(primary_db, repo / "vimusl.db.tar.gz")
        copy_asset(primary_files, repo / "vimusl.files.tar.gz")
        copy_asset(primary_db, repo / "vimusl.db")
        copy_asset(primary_files, repo / "vimusl.files")
        copy_asset(extra_db, repo / "vimusl-extra.db.tar.gz")
        copy_asset(extra_files, repo / "vimusl-extra.files.tar.gz")
        copy_asset(extra_db, repo / "vimusl-extra.db")
        copy_asset(extra_files, repo / "vimusl-extra.files")

        # Primary release staging.  Package copies in repo/x86_64 survive the
        # removal of the full staging tree.
        shutil.rmtree(full)
        full.mkdir(parents=True)
        for name in primary:
            copy_asset(repo / all_packages[name].name, full / all_packages[name].name)
        copy_asset(primary_db, full / "vimusl.db")
        copy_asset(primary_files, full / "vimusl.files")
        write_sums(full)

        # Extra release staging.
        extra_dir = ROOT / "repo" / "release-extra"
        shutil.rmtree(extra_dir, ignore_errors=True)
        extra_dir.mkdir(parents=True)
        for name in extra:
            copy_asset(repo / all_packages[name].name, extra_dir / all_packages[name].name)
        copy_asset(extra_db, extra_dir / "vimusl-extra.db")
        copy_asset(extra_files, extra_dir / "vimusl-extra.files")
        # One-request cache bundle for the installer.  GitHub rate-limits large
        # bursts of anonymous release-asset downloads (HTTP 429); extracting
        # this tarball into /var/cache/pacman/pkg avoids per-package downloads.
        bundle = extra_dir / "vimusl-packages.tar"
        no_bundle = set(cfg.get("release_extra", {}).get("no_cache_bundle", []))
        bundle_names = [n for n in sorted(all_packages)
                        if n not in extra_roots and n not in extra_custom
                        and n not in no_bundle]
        with tarfile.open(bundle, "w", format=tarfile.GNU_FORMAT) as tf:
            for name in bundle_names:
                p = repo / all_packages[name].name
                ti = tf.gettarinfo(str(p), arcname=p.name)
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = "root"
                ti.mode = 0o644
                with open(p, "rb") as fh:
                    tf.addfile(ti, fh)
        print(f"cache bundle: {bundle} ({bundle.stat().st_size} bytes, "
              f"{len(bundle_names)} packages)", flush=True)
        write_sums(extra_dir)

    print(f"primary: {len(primary)} packages + 3 metadata = {len(primary) + 3} assets in {full}")
    print(f"extra:   {len(extra)} packages + db/files + cache bundle + SHA256SUMS = {len(list((ROOT / 'repo' / 'release-extra').iterdir()))} assets in {ROOT / 'repo' / 'release-extra'}")

    from generate_site import generate_site
    generate_site(ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
