#!/usr/bin/env python3
"""Split the full repository build into the main, extra, extra2 and multilib stores.

GitHub allows at most 1000 assets per release.  build_repo.py produces a full
staging tree; this script splits it according to [release_extra],
[extra_packages], [extra_packages2] and [multilib] in build.toml, writes separate
pacman databases, and creates:

  repo/x86_64/          all packages + local databases
  repo/release/         v1 release staging (primary packages + db/files/SHA)
  repo/release-extra/   v1-extra staging (extra + cache bundle + db/files/SHA)
  repo/release-extra2/  v1-extra2 staging (LXDE/Ptyxis + db/files/SHA)
  repo/release-multilib/ v1-multilib staging (lib32 packages + db/files/SHA)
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
    if src.resolve() == dst.resolve():
        return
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

    extra2_roots = set(closure.get("extra2_only", []))
    extra2_custom = set(cfg.get("extra_packages2", {}).get("custom", []))
    extra2_names = (set(cfg.get("release_extra2", {}).get("packages", []))
                    | extra2_roots | extra2_custom)

    overlap = sorted(extra_names & extra2_names)
    if overlap:
        raise RuntimeError(f"packages classified in both extra and extra2: {overlap}")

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
    missing2 = sorted(extra2_names - set(all_packages))
    if missing2:
        raise RuntimeError(f"extra_packages2 packages missing from build: {missing2}")

    primary = {n: p for n, p in all_packages.items()
               if n not in extra_names and n not in extra2_names}
    extra = {n: p for n, p in all_packages.items() if n in extra_names}
    extra2 = {n: p for n, p in all_packages.items() if n in extra2_names}

    # Multilib packages live beside the main packages in repo/x86_64 and are
    # listed in build/multilib.json.  They have lib32-* names that cannot
    # collide with the primary/extra package names.
    multilib_manifest_path = ROOT / "build" / "multilib.json"
    multilib_manifest = {}
    multilib: dict[str, Path] = {}
    if multilib_manifest_path.exists():
        multilib_manifest = json.loads(multilib_manifest_path.read_text())
        for name, entry in sorted(multilib_manifest.get("packages", {}).items()):
            p = repo / entry["file"]
            if not p.exists():
                raise RuntimeError(f"multilib package missing from build: {p}")
            multilib[name] = p

    if len(primary) > 997:
        raise RuntimeError(f"primary release has {len(primary)} packages (max 997 so db/files/SHA fit in 1000 assets)")
    if len(extra) > 996:
        raise RuntimeError(f"extra release has {len(extra)} packages (max 996 so db/files + cache bundle + SHA fit in 1000 assets)")
    if len(extra2) > 997:
        raise RuntimeError(f"extra2 release has {len(extra2)} packages (max 997 so db/files/SHA fit in 1000 assets)")
    if len(multilib) > 997:
        raise RuntimeError(f"multilib release has {len(multilib)} packages (max 997 so db/files/SHA fit in 1000 assets)")

    with tempfile.TemporaryDirectory(prefix="vimusl-split-") as tmp_s:
        tmp = Path(tmp_s)
        primary_db, primary_files = make_db(tmp, "vimusl", list(primary.values()))
        extra_db, extra_files = make_db(tmp, "vimusl-extra", list(extra.values()))
        extra2_db, extra2_files = make_db(tmp, "vimusl-extra2", list(extra2.values()))
        multilib_db, multilib_files = (
            make_db(tmp, "vimusl-multilib", list(multilib.values())) if multilib else (None, None)
        )

        # Keep repo/x86_64 as a complete local copy with all four databases.
        keep = ({p.name for p in all_packages.values()}
                | {p.name for p in multilib.values()})
        for old in repo.glob("*.pkg.tar.zst"):
            if old.name not in keep:
                old.unlink()
        for p in all_packages.values():
            copy_asset(p, repo / p.name)
        for p in multilib.values():
            copy_asset(p, repo / p.name)
        for old in ("vimusl.db", "vimusl.files", "vimusl.db.tar.gz", "vimusl.files.tar.gz",
                    "vimusl-extra.db", "vimusl-extra.files",
                    "vimusl-extra.db.tar.gz", "vimusl-extra.files.tar.gz",
                    "vimusl-extra2.db", "vimusl-extra2.files",
                    "vimusl-extra2.db.tar.gz", "vimusl-extra2.files.tar.gz",
                    "vimusl-multilib.db", "vimusl-multilib.files",
                    "vimusl-multilib.db.tar.gz", "vimusl-multilib.files.tar.gz"):
            target = repo / old
            if target.exists() or target.is_symlink():
                target.unlink()
        for base, db_file, files_file in [
            ("vimusl", primary_db, primary_files),
            ("vimusl-extra", extra_db, extra_files),
            ("vimusl-extra2", extra2_db, extra2_files),
        ]:
            copy_asset(db_file, repo / f"{base}.db.tar.gz")
            copy_asset(files_file, repo / f"{base}.files.tar.gz")
            copy_asset(db_file, repo / f"{base}.db")
            copy_asset(files_file, repo / f"{base}.files")
        if multilib_db is not None and multilib_files is not None:
            for base, db_file, files_file in [("vimusl-multilib", multilib_db, multilib_files)]:
                copy_asset(db_file, repo / f"{base}.db.tar.gz")
                copy_asset(files_file, repo / f"{base}.files.tar.gz")
                copy_asset(db_file, repo / f"{base}.db")
                copy_asset(files_file, repo / f"{base}.files")

        # Primary release staging.
        shutil.rmtree(full)
        full.mkdir(parents=True)
        for name in primary:
            copy_asset(repo / all_packages[name].name, full / all_packages[name].name)
        copy_asset(primary_db, full / "vimusl.db")
        copy_asset(primary_files, full / "vimusl.files")
        write_sums(full)

        # Extra release staging with one-request cache bundle for the installer.
        extra_dir = ROOT / "repo" / "release-extra"
        shutil.rmtree(extra_dir, ignore_errors=True)
        extra_dir.mkdir(parents=True)
        for name in extra:
            copy_asset(repo / all_packages[name].name, extra_dir / all_packages[name].name)
        copy_asset(extra_db, extra_dir / "vimusl-extra.db")
        copy_asset(extra_files, extra_dir / "vimusl-extra.files")
        bundle = extra_dir / "vimusl-packages.tar"
        no_bundle = set(cfg.get("release_extra", {}).get("no_cache_bundle", []))
        bundle_names = [n for n in sorted(all_packages)
                        if n not in extra_roots and n not in extra_custom
                        and n not in extra2_roots and n not in extra2_custom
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

        # Extra2 (LXDE/Ptyxis overflow) release staging.
        extra2_dir = ROOT / "repo" / "release-extra2"
        shutil.rmtree(extra2_dir, ignore_errors=True)
        extra2_dir.mkdir(parents=True)
        for name in extra2:
            copy_asset(repo / all_packages[name].name, extra2_dir / all_packages[name].name)
        copy_asset(extra2_db, extra2_dir / "vimusl-extra2.db")
        copy_asset(extra2_files, extra2_dir / "vimusl-extra2.files")
        write_sums(extra2_dir)

        # Multilib release staging.
        multilib_dir = ROOT / "repo" / "release-multilib"
        shutil.rmtree(multilib_dir, ignore_errors=True)
        multilib_dir.mkdir(parents=True)
        for name, p in multilib.items():
            copy_asset(p, multilib_dir / p.name)
        if multilib_db is not None and multilib_files is not None:
            copy_asset(multilib_db, multilib_dir / "vimusl-multilib.db")
            copy_asset(multilib_files, multilib_dir / "vimusl-multilib.files")
        write_sums(multilib_dir)

    print(f"primary:  {len(primary)} packages + db/files/SHA = {len(list(full.iterdir()))} assets in {full}")
    print(f"extra:    {len(extra)} packages + db/files/checksum + cache bundle = {len(list((ROOT / 'repo' / 'release-extra').iterdir()))} assets in {ROOT / 'repo' / 'release-extra'}")
    print(f"extra2:   {len(extra2)} packages + db/files/SHA = {len(list((ROOT / 'repo' / 'release-extra2').iterdir()))} assets in {ROOT / 'repo' / 'release-extra2'}")
    print(f"multilib: {len(multilib)} packages + db/files/SHA = {len(list((ROOT / 'repo' / 'release-multilib').iterdir()))} assets in {ROOT / 'repo' / 'release-multilib'}")

    from generate_site import generate_site
    generate_site(ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
