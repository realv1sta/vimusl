#!/usr/bin/env python3
"""Build the vimusl pacman repository.

This tool downloads Alpine Linux (edge, musl) binary packages, repackages them
as Arch/pacman packages, builds vimusl's own meta/configuration packages, and
runs repo-add.  It intentionally needs no root privileges or container.

Usage:
    python3 scripts/build_repo.py [--out repo/x86_64] [--jobs 8] [--offline]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE = PROJECT_ROOT / ".cache"
ALPINE_MIRROR = "https://dl-cdn.alpinelinux.org/alpine"
REPO_NAME = "vimusl"
SCRIPT_VERSION = 3
SCRIPT_EPOCH = {".pre-install": "pre_install", ".post-install": "post_install",
                ".pre-upgrade": "pre_upgrade", ".post-upgrade": "post_upgrade",
                ".pre-deinstall": "pre_remove", ".post-deinstall": "post_remove"}
INSTALL_SCRIPT_NAMES = set(SCRIPT_EPOCH) | {".trigger", ".PKGINFO"}


def log(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"warning: {msg}", file=sys.stderr, flush=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(url: str, dest: Path, offline: bool = False, retries: int = 4) -> Path:
    """Download url to dest (cached).  Uses a .part file for atomicity."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    if offline:
        raise RuntimeError(f"offline mode: missing cached file {dest} ({url})")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "vimusl-repo-builder/1"})
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f, 1024 * 1024)
            tmp.replace(dest)
            return dest
        except Exception as e:  # noqa: BLE001 - retry all network errors
            last_err = e
            if tmp.exists():
                tmp.unlink()
            if attempt < retries:
                time.sleep(min(2 ** attempt, 15))
    raise RuntimeError(f"failed to download {url}: {last_err}")


# ---------------------------------------------------------------------------
# Alpine APKINDEX model
# ---------------------------------------------------------------------------

@dataclass
class ApkPackage:
    name: str
    version: str
    repo: str
    fields: dict[str, str]
    index: "AlpineIndex" = field(repr=False, default=None)  # type: ignore[assignment]

    @property
    def raw_depends(self) -> list[str]:
        return self.fields.get("D", "").split()

    @property
    def raw_provides(self) -> list[str]:
        return self.fields.get("p", "").split()

    @property
    def priority(self) -> int:
        try:
            return int(self.fields.get("k", "0") or 0)
        except ValueError:
            return 0

    @property
    def url(self) -> str:
        return f"{ALPINE_MIRROR}/{self.index.branch}/{self.repo}/{self.index.arch}/{self.name}-{self.version}.apk"


class AlpineIndex:
    def __init__(self, cache: Path, branch: str, repos: list[str], arch: str = "x86_64", offline: bool = False):
        self.cache = cache
        self.branch = branch
        self.repos = repos
        self.arch = arch
        self.offline = offline
        self.packages: dict[str, ApkPackage] = {}
        self.providers: dict[str, list[ApkPackage]] = defaultdict(list)
        self._load()

    def _index_path(self, repo: str) -> Path:
        return self.cache / "index" / self.branch / repo / self.arch / "APKINDEX"

    def _load(self) -> None:
        for repo in self.repos:
            idx = self._index_path(repo)
            if not idx.exists():
                tarball = self.cache / "index" / self.branch / repo / self.arch / "APKINDEX.tar.gz"
                fetch(f"{ALPINE_MIRROR}/{self.branch}/{repo}/{self.arch}/APKINDEX.tar.gz", tarball, self.offline)
                with tarfile.open(tarball, "r:*") as t:
                    member = t.getmember("APKINDEX")
                    data = t.extractfile(member).read()  # type: ignore[union-attr]
                idx.parent.mkdir(parents=True, exist_ok=True)
                idx.write_bytes(data)
            text = idx.read_text(encoding="utf-8", errors="replace")
            for block in text.strip().split("\n\n"):
                fields: dict[str, str] = {}
                for line in block.splitlines():
                    if len(line) > 1 and line[1] == ":":
                        fields[line[0]] = line[2:]
                if "P" not in fields or "V" not in fields:
                    continue
                pkg = ApkPackage(fields["P"], fields["V"], repo, fields, self)
                # main has priority over community if a name ever exists in both.
                if pkg.name in self.packages:
                    old = self.packages[pkg.name]
                    if self.repos.index(repo) >= self.repos.index(old.repo):
                        continue
                self.packages[pkg.name] = pkg
            log(f"loaded {repo}: {len(self.packages)} packages so far")
        for pkg in self.packages.values():
            for token in pkg.raw_provides:
                key = token.split("=", 1)[0]
                self.providers[key].append(pkg)

    def candidates(self, key: str) -> list[ApkPackage]:
        seen: set[str] = set()
        out: list[ApkPackage] = []
        for p in self.providers.get(key, []):
            if p.name not in seen:
                seen.add(p.name)
                out.append(p)
        # Highest provider priority wins; main before community; shorter and
        # lexicographically earlier names break ties deterministically.
        out.sort(key=lambda p: (-p.priority, self.repos.index(p.repo), len(p.name), p.name))
        return out


# ---------------------------------------------------------------------------
# Custom packages
# ---------------------------------------------------------------------------

@dataclass
class CustomPackage:
    name: str
    version: str
    desc: str
    url: str
    licenses: list[str]
    arch: str
    depends: list[str]
    provides: list[str]
    conflicts: list[str]
    replaces: list[str]
    optdepends: list[str]
    symlinks: dict[str, str]
    raw: dict[str, Any]
    directory: Path

    @property
    def pkgver(self) -> str:
        return self.version.rsplit("-", 1)[0]

    @property
    def pkgrel(self) -> str:
        return self.version.rsplit("-", 1)[1]


def load_custom_packages(packages_dir: Path) -> dict[str, CustomPackage]:
    result: dict[str, CustomPackage] = {}
    for manifest in sorted(packages_dir.glob("*/package.json")):
        data = json.loads(manifest.read_text())
        name = data["name"]
        if manifest.parent.name != name:
            raise ValueError(f"{manifest}: package name {name!r} does not match directory")
        if name in result:
            raise ValueError(f"duplicate custom package {name}")
        result[name] = CustomPackage(
            name=name,
            version=data["version"],
            desc=data["desc"],
            url=data.get("url", ""),
            licenses=data.get("license", ["MIT"]),
            arch=data.get("arch", "any"),
            depends=list(data.get("depends", [])),
            provides=list(data.get("provides", [])),
            conflicts=list(data.get("conflicts", [])),
            replaces=list(data.get("replaces", [])),
            optdepends=list(data.get("optdepends", [])),
            symlinks=dict(data.get("symlinks", {})),
            raw=data,
            directory=manifest.parent,
        )
    return result


# ---------------------------------------------------------------------------
# Dependency closure
# ---------------------------------------------------------------------------

@dataclass
class ResolvedDep:
    kind: str  # "alpine" or "custom"
    name: str
    raw: str = ""


@dataclass
class Closure:
    custom: dict[str, CustomPackage]
    selected: dict[str, ApkPackage]
    deps: dict[str, list[str]]  # key: "alpine:<name>" or "custom:<name>"
    resolutions: list[dict[str, Any]]
    ambiguous: list[dict[str, Any]]


def dep_base_name(token: str) -> str:
    """Return the lookup key of an APK dependency token, or '' to ignore it."""
    if not token or token.startswith("!"):
        return ""
    if token.startswith("pc:"):
        return ""
    if token.startswith("so:") or token.startswith("cmd:"):
        return token.split("=", 1)[0]
    if token.startswith("/"):
        return token.split("=", 1)[0]
    return re.split(r"[<>=~]", token, maxsplit=1)[0]


class Resolver:
    def __init__(self, index: AlpineIndex, custom: dict[str, CustomPackage], config: dict[str, Any]):
        self.index = index
        self.custom = custom
        self.config = config
        self.virtuals: dict[str, str] = dict(config.get("virtuals", {}))
        self.alpine_aliases: dict[str, str] = dict(config.get("alpine_aliases", {}))
        self.provider_preferences: dict[str, str] = dict(config.get("provider_preferences", {}))
        self.overrides: dict[str, dict[str, Any]] = dict(config.get("overrides", {}))
        self.custom_providers: dict[str, list[str]] = defaultdict(list)
        for cname, cpkg in custom.items():
            for prov in cpkg.provides:
                self.custom_providers[prov.split("=", 1)[0]].append(cname)
        self.ambiguous: list[dict[str, Any]] = []
        self.selected: set[str] = set()
        self.resolutions: list[dict[str, Any]] = []

    def _custom_for(self, key: str) -> str | None:
        if key in self.custom:
            return key
        if key in self.virtuals:
            return self.virtuals[key]
        if key in self.custom_providers:
            return sorted(self.custom_providers[key])[0]
        return None

    def resolve(self, raw_token: str, requester: str) -> ResolvedDep | None:
        key = dep_base_name(raw_token)
        if not key:
            return None
        # Install-if and conflict entries are never dependencies.
        if key in self.custom:
            return ResolvedDep("custom", key, raw_token)
        if key in self.virtuals:
            return ResolvedDep("custom", self.virtuals[key], raw_token)
        # Prefer a custom package that provides this name/virtual.
        if key in self.custom_providers:
            return ResolvedDep("custom", sorted(self.custom_providers[key])[0], raw_token)
        if key in self.alpine_aliases:
            alias = self.alpine_aliases[key]
            if alias in self.custom:
                return ResolvedDep("custom", alias, raw_token)
            if alias in self.index.packages:
                return ResolvedDep("alpine", alias, raw_token)
            raise RuntimeError(f"alpine_aliases maps {key!r} to unknown package {alias!r}")
        if key in self.index.packages:
            return ResolvedDep("alpine", key, raw_token)
        cands = self.index.candidates(key)
        if not cands:
            raise RuntimeError(f"cannot resolve dependency {raw_token!r} required by {requester}")
        # A configured provider preference overrides APK provider priority.
        forced = self.provider_preferences.get(key)
        if forced:
            chosen = next((c for c in cands if c.name == forced), None)
            if chosen is None:
                raise RuntimeError(f"provider_preferences maps {key!r} to unavailable package {forced!r}")
        else:
            # Prefer a provider already selected, then APK provider_priority.
            chosen = next((c for c in cands if c.name in self.selected), cands[0])
        if len(cands) > 1:
            self.ambiguous.append({"requester": requester, "dep": raw_token, "chosen": chosen.name,
                                   "candidates": [c.name for c in cands[:8]]})
        return ResolvedDep("alpine", chosen.name, raw_token)

    def overridden_depends(self, pkg: ApkPackage) -> list[str]:
        ov = self.overrides.get(pkg.name, {})
        remove = set(ov.get("remove_depends", []))
        result: list[ResolvedDep] = []
        for raw in pkg.raw_depends:
            base = dep_base_name(raw)
            if base in remove or raw in remove:
                continue
            res = self.resolve(raw, f"alpine:{pkg.name}")
            if res is not None:
                result.append(res)
        for raw in ov.get("add_depends", []):
            res = self.resolve(raw, f"alpine:{pkg.name}")
            if res is None:
                raise RuntimeError(f"bad add_depends entry {raw!r} for {pkg.name}")
            result.append(res)
        self.resolutions.append({"requester": f"alpine:{pkg.name}", "deps": [{"raw": r.raw, "resolved": f"{r.kind}:{r.name}"} for r in result]})
        names: list[str] = []
        for r in result:
            n = r.name
            if r.kind == "alpine" and n == pkg.name:
                continue
            if n not in names:
                names.append(n)
        return sorted(names)


def compute_closure(index: AlpineIndex, custom: dict[str, CustomPackage], config: dict[str, Any]) -> Closure:
    resolver = Resolver(index, custom, config)
    selected: dict[str, ApkPackage] = {}
    deps: dict[str, list[str]] = {}
    queue: deque[ApkPackage] = deque()

    def add_resolved(res: ResolvedDep, requester: str) -> None:
        if res.kind == "alpine" and res.name not in selected:
            pkg = index.packages[res.name]
            selected[pkg.name] = pkg
            queue.append(pkg)

    # Custom packages are all included in the repository.  Their dependencies
    # seed the Alpine closure.
    for cname, cpkg in custom.items():
        resolved_deps: list[str] = []
        for raw in cpkg.depends:
            res = resolver.resolve(raw, f"custom:{cname}")
            if res is None:
                continue
            if res.name == cname:
                raise RuntimeError(f"custom package {cname} depends on itself")
            resolved_deps.append(res.name)
            add_resolved(res, f"custom:{cname}")
            resolver.resolutions.append({"requester": f"custom:{cname}", "raw": raw, "resolved": f"{res.kind}:{res.name}"})
        deps[f"custom:{cname}"] = sorted(dict.fromkeys(resolved_deps))

    while queue:
        pkg = queue.popleft()
        d = resolver.overridden_depends(pkg)
        deps[f"alpine:{pkg.name}"] = d
        for name in d:
            if name in custom:
                continue
            if name not in selected:
                if name not in index.packages:
                    raise RuntimeError(f"{pkg.name}: dependency {name} is not an Alpine package")
                selected[name] = index.packages[name]
                queue.append(selected[name])

    # Validate custom dependencies are either custom or selected Alpine.
    for cname, cpkg in custom.items():
        for name in deps[f"custom:{cname}"]:
            if name not in custom and name not in selected:
                raise RuntimeError(f"custom:{cname}: dependency {name} missing from closure")

    # Validate all Alpine deps exist in selected/custom.
    for key, dlist in deps.items():
        if not key.startswith("alpine:"):
            continue
        for name in dlist:
            if name not in custom and name not in selected:
                raise RuntimeError(f"{key}: dependency {name} missing from closure")

    # Keep only resolution log entries for selected packages/custom packages.
    resolutions = [r for r in resolver.resolutions if r["requester"].split(":", 1)[1] in selected or r["requester"].startswith("custom:")]
    ambiguous = [a for a in resolver.ambiguous if a["requester"].split(":", 1)[1] in selected or a["requester"].startswith("custom:")]
    ambiguous.sort(key=lambda a: (a["requester"], a["dep"]))
    return Closure(custom=custom, selected=dict(sorted(selected.items())), deps=deps,
                   resolutions=resolutions, ambiguous=ambiguous)


# ---------------------------------------------------------------------------
# Version / metadata helpers
# ---------------------------------------------------------------------------

def split_alpine_version(version: str) -> tuple[str, str, str]:
    """Return (epoch, pkgver, pkgrel) with Arch-compatible components."""
    epoch = ""
    rest = version
    m = re.match(r"^(\d+):(.*)$", rest)
    if m:
        epoch, rest = m.groups()
    if "-r" not in rest:
        # Should not happen in APKINDEX, but keep the builder usable.
        pkgver, rel = rest, "1"
    else:
        pkgver, rel = rest.rsplit("-r", 1)
    pkgver = pkgver.replace("-", "_")
    if not rel.isdigit():
        pkgver, rel = f"{pkgver}_{rel}", "1"
    return epoch, pkgver, rel


def arch_version(epoch: str, pkgver: str, pkgrel: str) -> str:
    return f"{epoch}:{pkgver}-{pkgrel}" if epoch else f"{pkgver}-{pkgrel}"


def pkg_filename(name: str, epoch: str, pkgver: str, pkgrel: str, arch: str) -> str:
    ver = f"{epoch}:{pkgver}-{pkgrel}" if epoch else f"{pkgver}-{pkgrel}"
    return f"{name}-{ver}-{arch}.pkg.tar.zst"


def sanitize_desc(text: str) -> str:
    return " ".join(text.replace("\n", " ").split())


def tarinfo(name: str, *, mode: int = 0o644, size: int = 0, mtime: int = 0, type_: bytes = tarfile.REGTYPE,
            linkname: str = "") -> tarfile.TarInfo:
    ti = tarfile.TarInfo(name)
    ti.mode = mode & 0o7777
    ti.size = size
    ti.mtime = int(mtime)
    ti.uid = 0
    ti.gid = 0
    ti.uname = "root"
    ti.gname = "root"
    ti.type = type_
    ti.linkname = linkname
    return ti


def add_bytes(tf: tarfile.TarFile, name: str, data: bytes, mode: int, mtime: int) -> None:
    tf.addfile(tarinfo(name, mode=mode, size=len(data), mtime=mtime), io.BytesIO(data))


def add_symlink(tf: tarfile.TarFile, name: str, target: str, mtime: int) -> None:
    tf.addfile(tarinfo(name, mode=0o777, mtime=mtime, type_=tarfile.SYMTYPE, linkname=target))


def add_dir(tf: tarfile.TarFile, name: str, mode: int, mtime: int) -> None:
    tf.addfile(tarinfo(name.rstrip("/") + "/", mode=mode, mtime=mtime, type_=tarfile.DIRTYPE))


def compress_zstd(data: bytes, level: int) -> bytes:
    proc = subprocess.run(["zstd", "-q", "-T0", f"-{level}", "-c"], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(f"zstd failed: {proc.stderr.decode(errors='replace')}")
    return proc.stdout


def build_pkg_archive(out_path: Path, *, pkginfo: str, install: str | None,
                      files: list[tuple[str, Path | bytes, int]], symlinks: list[tuple[str, str]],
                      mtree: bytes | None, mtime: int, zstd_level: int) -> None:
    """Create a .pkg.tar.zst.

    files: (archive_name, source Path or bytes, mode)
    symlinks: (archive_name, target)
    """
    # Build the payload tar in memory/file, then compress via zstd.
    raw_tar = tempfile.NamedTemporaryFile(prefix="vimusl-tar-", suffix=".tar", delete=False)
    raw_tar_path = Path(raw_tar.name)
    raw_tar.close()
    try:
        with tarfile.open(raw_tar_path, "w", format=tarfile.PAX_FORMAT) as tf:
            add_bytes(tf, ".PKGINFO", pkginfo.encode(), 0o644, mtime)
            if mtree is not None:
                add_bytes(tf, ".MTREE", mtree, 0o644, mtime)
            if install is not None:
                add_bytes(tf, ".INSTALL", install.encode(), 0o755, mtime)
            for name, src, mode in files:
                if isinstance(src, bytes):
                    data = src
                else:
                    data = src.read_bytes()
                add_bytes(tf, name, data, mode, mtime)
            for name, target in symlinks:
                add_symlink(tf, name, target, mtime)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(raw_tar_path, "rb") as f:
            data = f.read()
        out_path.write_bytes(compress_zstd(data, zstd_level))
    finally:
        raw_tar_path.unlink(missing_ok=True)


def make_mtree(stage: Path, mtime: int) -> bytes | None:
    """Generate a gzip-compressed .MTREE using bsdtar, rewriting uid/gid to 0."""
    if shutil.which("bsdtar") is None:
        return None
    proc = subprocess.run(
        ["bsdtar", "--format=mtree",
         "--options=!all,use-set,type,uid,gid,mode,time,size,md5,sha256,link",
         "-cf", "-", "."],
        cwd=stage, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        warn(f"bsdtar mtree generation failed in {stage}: {proc.stderr.decode(errors='replace')}")
        return None
    text = proc.stdout.decode("utf-8", errors="surrogateescape")
    text = re.sub(r" uid=\d+ gid=\d+", " uid=0 gid=0", text)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(text.encode("utf-8", errors="surrogateescape"))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# APK extraction / repackaging
# ---------------------------------------------------------------------------

HIDDEN_METADATA = {
    ".PKGINFO", ".pre-install", ".post-install", ".pre-upgrade", ".post-upgrade",
    ".pre-deinstall", ".post-deinstall", ".trigger", ".replaces", ".hash",
}


def safe_relpath(name: str) -> PurePosixPath:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"unsafe path in archive: {name!r}")
    if str(p) in ("", "."):
        return p
    return p


def extract_apk(apk: Path, stage: Path) -> dict[str, str]:
    """Extract an APK into stage; return hidden Alpine scripts/metadata."""
    scripts: dict[str, str] = {}
    pending_hardlinks: list[tuple[str, str]] = []
    dir_modes: dict[Path, int] = {}
    with tarfile.open(apk, "r:*") as tf:
        for m in tf.getmembers():
            name = m.name
            while name.startswith("./"):
                name = name[2:]
            base = PurePosixPath(name).name
            if len(PurePosixPath(name).parts) == 1 and (base in HIDDEN_METADATA or base.startswith(".SIGN")):
                if m.isfile() and ((base in SCRIPT_EPOCH) or base in (".PKGINFO", ".trigger", ".replaces")):
                    f = tf.extractfile(m)
                    if f is not None:
                        scripts[base] = f.read().decode("utf-8", errors="replace")
                continue
            rel = safe_relpath(name)
            if str(rel) in ("", "."):
                continue
            dest = stage / rel
            if m.isdir():
                dest.mkdir(parents=True, exist_ok=True)
                dir_modes[dest] = m.mode & 0o7777
            elif m.isfile():
                dest.parent.mkdir(parents=True, exist_ok=True)
                f = tf.extractfile(m)
                if f is None:
                    raise RuntimeError(f"cannot read {name} from {apk}")
                with open(dest, "wb") as out:
                    shutil.copyfileobj(f, out, 1024 * 1024)
                os.chmod(dest, m.mode & 0o7777)
                # Preserve mtime (for mtree) on files.
                os.utime(dest, (m.mtime, m.mtime))
            elif m.issym():
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists() or dest.is_symlink():
                    dest.unlink()
                os.symlink(m.linkname, dest)
            elif m.islnk():
                pending_hardlinks.append((name, m.linkname))
            else:
                warn(f"skipping unsupported tar entry {name} in {apk}")
    for name, target in pending_hardlinks:
        dest = stage / safe_relpath(name)
        src = stage / safe_relpath(target)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.exists():
            if dest.exists() or dest.is_symlink():
                dest.unlink()
            os.link(src, dest)
        else:
            warn(f"hardlink target {target} for {name} missing in {apk}")
    # Apply directory modes bottom-up so read-only directories were writable
    # during extraction.
    for d in sorted(dir_modes, key=lambda p: len(p.parts), reverse=True):
        os.chmod(d, dir_modes[d])
    return scripts


def wrap_install_script(scripts: dict[str, str], append: dict[str, str] | None = None) -> str | None:
    append = append or {}
    funcs: dict[str, str] = {}
    for apkname, func in SCRIPT_EPOCH.items():
        if apkname in scripts:
            body = scripts[apkname].replace("\r\n", "\n")
            lines = body.splitlines()
            if lines and lines[0].startswith("#!"):
                lines = lines[1:]
            funcs[func] = "\n".join(lines).strip("\n")
    for func, body in append.items():
        if func not in ("pre_install", "post_install", "pre_upgrade", "post_upgrade", "pre_remove", "post_remove"):
            raise ValueError(f"unknown install function {func}")
        body = body.strip("\n")
        if func in funcs:
            funcs[func] = funcs[func] + "\n\n" + body
        else:
            funcs[func] = body
    if not funcs:
        return None
    path_line = ('PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:'
                 '/usr/lib/vimusl/bin"; export PATH')
    out = ["# Generated by vimusl from Alpine package scripts.", ""]
    for func in ("pre_install", "post_install", "pre_upgrade", "post_upgrade", "pre_remove", "post_remove"):
        if func in funcs:
            out.append(f"{func}() {{")
            out.append(path_line)
            out.append(funcs[func])
            out.append("}")
            out.append("")
    return "\n".join(out)


def repaired_alpine_script(scripts: dict[str, str], pkgname: str) -> dict[str, str]:
    """Patch Alpine-specific commands that do not exist in a pacman system."""
    fixed: dict[str, str] = {}
    for key, body in scripts.items():
        if key in SCRIPT_EPOCH:
            # Alpine packages occasionally compare versions against a hard-coded
            # old release or query installed packages using apk-tools.  These
            # conditions are only upgrade notices/migrations; make them false.
            body = re.sub(r"\$\(apk version -t [^)]*\)", "false", body)
            body = re.sub(r"\bapk info -e [A-Za-z0-9_.+~-]+(?:\s*>\s*/dev/null)?", "false", body)
        if "apk " in body:
            lines = [ln.strip() for ln in body.splitlines()
                     if not ln.strip().startswith("#") and "apk " in ln]
            for ln in lines:
                warn(f"{pkgname}: {key} references apk: {ln[:120]}")
        fixed[key] = body
    return fixed


def build_alpine_package(pkg: ApkPackage, closure: Closure, config: dict[str, Any], out_path: Path,
                         mtime: int, zstd_level: int) -> None:
    ov = config.get("overrides", {}).get(pkg.name, {})
    tmp_parent = Path(tempfile.mkdtemp(prefix=f"vimusl-{pkg.name}-"))
    stage = tmp_parent / "stage"
    stage.mkdir()
    try:
        apk_path = pkg.index.cache / "apk" / pkg.index.branch / pkg.repo / pkg.index.arch / f"{pkg.name}-{pkg.version}.apk"
        scripts = extract_apk(apk_path, stage)

        # Exclude files that vimusl ships elsewhere.
        for rel in ov.get("exclude_paths", []):
            target = stage / safe_relpath(rel)
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)

        # Modify text files shipped by the upstream package.
        for rel, addition in ov.get("file_appends", {}).items():
            target = stage / safe_relpath(rel)
            if not target.is_file():
                raise RuntimeError(f"{pkg.name}: cannot append to missing file {rel}")
            data = target.read_bytes()
            if not data.endswith(b"\n"):
                data += b"\n"
            data += addition.encode()
            target.write_bytes(data)

        # Patch hard-coded paths/properties in upstream binaries if requested.
        for rel, patches in ov.get("binary_patches", {}).items():
            target = stage / safe_relpath(rel)
            data = target.read_bytes()
            for old, new in patches:
                needle = old.encode() + b"\0"
                repl = new.encode() + b"\0"
                if len(repl) > len(needle):
                    raise RuntimeError(f"{pkg.name}: binary patch replacement too long in {rel}: {old!r} -> {new!r}")
                repl = repl + b"\0" * (len(needle) - len(repl))
                count = data.count(needle)
                if count != 1:
                    raise RuntimeError(f"{pkg.name}: expected exactly one occurrence of {old!r} in {rel}, found {count}")
                data = data.replace(needle, repl)
            target.write_bytes(data)

        # Add curated symlinks.
        symlinks_added: list[tuple[str, str]] = []
        for dest_rel, target in ov.get("add_symlinks", {}).items():
            rel = str(safe_relpath(dest_rel))
            target_path = stage / rel
            if target_path.exists() or target_path.is_symlink():
                if target_path.is_symlink() and os.readlink(target_path) == target:
                    pass
                else:
                    raise RuntimeError(f"{pkg.name}: cannot add symlink {rel}: path already exists")
            else:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                # Replace an existing directory with a symlink only if empty.
                if target_path.is_dir():
                    target_path.rmdir()
                os.symlink(target, target_path)
            symlinks_added.append((rel, target))

        # Normalise script content.
        if not ov.get("keep_scripts", True):
            scripts = {k: v for k, v in scripts.items() if k not in SCRIPT_EPOCH}
        drop_funcs = set(ov.get("drop_functions", []))
        if drop_funcs:
            scripts = {k: v for k, v in scripts.items() if SCRIPT_EPOCH.get(k) not in drop_funcs}
        scripts = repaired_alpine_script(scripts, pkg.name)
        install = wrap_install_script(scripts, ov.get("script_append"))

        epoch, pkgver, pkgrel = split_alpine_version(pkg.version)
        arch = {"noarch": "any", "x86_64": "x86_64"}.get(pkg.fields.get("A", "x86_64"), pkg.fields.get("A", "x86_64"))
        deps = closure.deps.get(f"alpine:{pkg.name}", [])

        files: list[tuple[str, Path, int]] = []
        symlinks: list[tuple[str, str]] = []
        dirs: list[tuple[str, int]] = []
        backup: list[str] = []
        installed_size = 0
        for root, dirnames, filenames in os.walk(stage):
            dirnames.sort()
            filenames.sort()
            rootp = Path(root)
            relroot = rootp.relative_to(stage)
            for d in dirnames:
                p = rootp / d
                rel = (relroot / d).as_posix()
                if p.is_symlink():
                    symlinks.append((rel, os.readlink(p)))
                else:
                    dirs.append((rel, p.stat().st_mode & 0o7777))
            for f in filenames:
                p = rootp / f
                rel = (relroot / f).as_posix()
                if p.is_symlink():
                    symlinks.append((rel, os.readlink(p)))
                elif p.is_file():
                    st = p.stat()
                    files.append((rel, p, st.st_mode & 0o7777))
                    installed_size += st.st_size
                    if rel.startswith("etc/"):
                        backup.append(rel)
                else:
                    warn(f"{pkg.name}: skipping non-regular file {rel}")
        backup.sort()

        provides: list[str] = []
        for token in pkg.raw_provides:
            if token.startswith(("so:", "cmd:", "pc:", "/")) or "=" in token:
                key = token.split("=", 1)[0]
                if token.startswith(("so:", "cmd:", "pc:", "/")):
                    continue
                key = key.lstrip("!")
                if key and key not in provides:
                    provides.append(key)
        # Be explicit about our virtual package handling for consumers.
        # (Resolver already mapped these dependencies to custom package names.)

        pkginfo_lines = [
            f"pkgname = {pkg.name}",
            f"pkgbase = {pkg.name}",
            f"pkgver = {arch_version(epoch, pkgver, pkgrel)}",
            f"pkgdesc = {sanitize_desc(pkg.fields.get('T', ''))}",
            f"url = {pkg.fields.get('U', '')}",
            f"builddate = {mtime}",
            "packager = vimusl <https://github.com/realv1sta/vimusl>",
            f"size = {installed_size}",
            f"arch = {arch}",
        ]
        for lic in pkg.fields.get("L", "").split():
            pkginfo_lines.append(f"license = {lic}")
        for d in deps:
            pkginfo_lines.append(f"depend = {d}")
        for prov in provides:
            pkginfo_lines.append(f"provides = {prov}")
        for rep in backup:
            pkginfo_lines.append(f"backup = {rep}")
        pkginfo_lines.append("")  # trailing empty line like makepkg
        pkginfo = "\n".join(pkginfo_lines) + "\n"

        mtree = make_mtree(stage, mtime)

        all_files: list[tuple[str, Path | bytes, int]] = []
        for rel, p, mode in files:
            all_files.append((rel, p, mode))
        # Directories are added too; pacman tracks empty directories properly.
        payload_tar = tempfile.NamedTemporaryFile(prefix="vimusl-payload-", suffix=".tar", delete=False)
        payload_tar_path = Path(payload_tar.name)
        payload_tar.close()
        try:
            with tarfile.open(payload_tar_path, "w", format=tarfile.PAX_FORMAT) as tf:
                add_bytes(tf, ".PKGINFO", pkginfo.encode(), 0o644, mtime)
                if mtree is not None:
                    add_bytes(tf, ".MTREE", mtree, 0o644, mtime)
                if install is not None:
                    add_bytes(tf, ".INSTALL", install.encode(), 0o755, mtime)
                for rel, mode in dirs:
                    add_dir(tf, rel, mode, mtime)
                for rel, p, mode in all_files:
                    tf.addfile(tarinfo(rel, mode=mode, size=p.stat().st_size, mtime=mtime), open(p, "rb"))
                for rel, target in sorted(symlinks):
                    add_symlink(tf, rel, target, mtime)
            data = payload_tar_path.read_bytes()
        finally:
            payload_tar_path.unlink(missing_ok=True)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(compress_zstd(data, zstd_level))
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)


# ---------------------------------------------------------------------------
# Building custom packages
# ---------------------------------------------------------------------------

def build_custom_package(pkg: CustomPackage, out_path: Path, mtime: int, zstd_level: int) -> None:
    files_dir = pkg.directory / "files"
    files: list[tuple[str, Path | bytes, int]] = []
    symlinks: list[tuple[str, str]] = [(str(safe_relpath(k)), v) for k, v in sorted(pkg.symlinks.items())]
    backup: list[str] = []
    dirs: list[tuple[str, int]] = []
    installed_size = 0
    if files_dir.is_dir():
        for root, dirnames, filenames in os.walk(files_dir):
            dirnames.sort()
            filenames.sort()
            rootp = Path(root)
            relroot = rootp.relative_to(files_dir)
            for d in dirnames:
                p = rootp / d
                rel = (relroot / d).as_posix()
                if p.is_symlink():
                    symlinks.append((rel, os.readlink(p)))
                else:
                    dirs.append((rel, p.stat().st_mode & 0o7777))
            for f in filenames:
                p = rootp / f
                rel = (relroot / f).as_posix()
                if p.is_symlink():
                    symlinks.append((rel, os.readlink(p)))
                else:
                    st = p.stat()
                    files.append((rel, p, st.st_mode & 0o7777))
                    installed_size += st.st_size
                    if rel.startswith("etc/"):
                        backup.append(rel)
    backup.sort()
    pkginfo_lines = [
        f"pkgname = {pkg.name}",
        f"pkgbase = {pkg.name}",
        f"pkgver = {pkg.version}",
        f"pkgdesc = {sanitize_desc(pkg.desc)}",
        f"url = {pkg.url}",
        f"builddate = {mtime}",
        "packager = vimusl <https://github.com/realv1sta/vimusl>",
        f"size = {installed_size}",
        f"arch = {pkg.arch}",
    ]
    for lic in pkg.licenses:
        pkginfo_lines.append(f"license = {lic}")
    for d in pkg.depends:
        pkginfo_lines.append(f"depend = {d}")
    for p in pkg.provides:
        pkginfo_lines.append(f"provides = {p}")
    for c in pkg.conflicts:
        pkginfo_lines.append(f"conflict = {c}")
    for r in pkg.replaces:
        pkginfo_lines.append(f"replaces = {r}")
    for o in pkg.optdepends:
        pkginfo_lines.append(f"optdepend = {o}")
    for b in backup:
        pkginfo_lines.append(f"backup = {b}")
    pkginfo = "\n".join(pkginfo_lines) + "\n\n"

    install_path = pkg.directory / "install.sh"
    install = install_path.read_text() if install_path.exists() else None
    # .INSTALL files must contain function definitions only.  Strip a leading
    # shebang if present.
    if install and install.startswith("#!"):
        install = "\n".join(install.splitlines()[1:]).lstrip("\n")

    def build_mtree_from_custom() -> bytes | None:
        tmp = Path(tempfile.mkdtemp(prefix="vimusl-mtree-"))
        try:
            for rel, mode in dirs:
                dest = tmp / rel
                dest.mkdir(parents=True, exist_ok=True)
                os.chmod(dest, mode)
            for rel, src, mode in files:
                dest = tmp / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(src, bytes):
                    dest.write_bytes(src)
                else:
                    shutil.copy2(src, dest)
                os.chmod(dest, mode)
            for rel, target in symlinks:
                dest = tmp / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(target, dest)
            return make_mtree(tmp, mtime)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    mtree = build_mtree_from_custom()

    raw = tempfile.NamedTemporaryFile(prefix="vimusl-custom-", suffix=".tar", delete=False)
    raw_path = Path(raw.name)
    raw.close()
    try:
        with tarfile.open(raw_path, "w", format=tarfile.PAX_FORMAT) as tf:
            add_bytes(tf, ".PKGINFO", pkginfo.encode(), 0o644, mtime)
            if mtree is not None:
                add_bytes(tf, ".MTREE", mtree, 0o644, mtime)
            if install:
                add_bytes(tf, ".INSTALL", install.encode(), 0o755, mtime)
            for rel, mode in dirs:
                add_dir(tf, rel, mode, mtime)
            for rel, src, mode in files:
                if isinstance(src, bytes):
                    add_bytes(tf, rel, src, mode, mtime)
                else:
                    tf.addfile(tarinfo(rel, mode=mode, size=src.stat().st_size, mtime=mtime), open(src, "rb"))
            for rel, target in sorted(symlinks):
                add_symlink(tf, rel, target, mtime)
        data = raw_path.read_bytes()
    finally:
        raw_path.unlink(missing_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(compress_zstd(data, zstd_level))


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def download_apks(closure: Closure, cache: Path, jobs: int, offline: bool) -> dict[str, Path]:
    def one(pkg: ApkPackage) -> tuple[str, Path]:
        dest = cache / "apk" / pkg.index.branch / pkg.repo / pkg.index.arch / f"{pkg.name}-{pkg.version}.apk"
        fetch(pkg.url, dest, offline)
        return pkg.name, dest

    result: dict[str, Path] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        futs = {ex.submit(one, pkg): pkg for pkg in closure.selected.values()}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            pkg = futs[fut]
            try:
                name, path = fut.result()
            except Exception as e:  # noqa: BLE001
                for f in futs:
                    f.cancel()
                raise RuntimeError(f"download failed for {pkg.name}-{pkg.version}: {e}") from e
            result[name] = path
            done += 1
            if done % 25 == 0 or done == len(futs):
                log(f"downloaded {done}/{len(futs)} APKs")
    return result


def state_hash(pkg: ApkPackage, ov: dict[str, Any], deps: list[str]) -> str:
    h = hashlib.sha256()
    h.update(f"script-v{SCRIPT_VERSION}".encode())
    h.update(pkg.name.encode())
    h.update(pkg.version.encode())
    h.update(pkg.repo.encode())
    h.update(json.dumps(ov, sort_keys=True, default=str).encode())
    # Resolved dependency names are embedded in .PKGINFO, so alias and provider
    # preference changes must invalidate the cached repack even when the
    # upstream package itself did not change.
    h.update(json.dumps(deps).encode())
    return h.hexdigest()


def build_repo(args: argparse.Namespace) -> int:
    project = PROJECT_ROOT
    cache = Path(args.cache).resolve()
    out_dir = Path(args.out).resolve()
    config = tomllib.loads((project / "build.toml").read_text())
    custom = load_custom_packages(project / "packages")
    a = config.get("alpine", {})
    index = AlpineIndex(cache, a.get("branch", "edge"), list(a.get("repos", ["main", "community"])),
                        offline=args.offline)
    closure = compute_closure(index, custom, config)

    # Reports
    build_info_dir = project / "build"
    build_info_dir.mkdir(exist_ok=True)
    (build_info_dir / "closure.json").write_text(json.dumps({
        "alpine": {n: {"version": p.version, "repo": p.repo} for n, p in closure.selected.items()},
        "custom": {n: p.version for n, p in closure.custom.items()},
        "deps": closure.deps,
        "ambiguous": closure.ambiguous,
    }, indent=2, sort_keys=True) + "\n")
    log(f"closure: {len(closure.selected)} Alpine packages + {len(closure.custom)} custom packages")
    if closure.ambiguous:
        log(f"{len(closure.ambiguous)} virtual dependencies needed provider selection (see build/closure.json)")
    if args.plan:
        log("plan only: closure computed; not downloading or building packages")
        return 0

    t_start = time.time()
    apks = download_apks(closure, cache, args.jobs, args.offline)

    # Create output dir and clean previous repository artifacts.
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.pkg.tar.*"):
        old.unlink()
    for old in out_dir.glob(f"{REPO_NAME}.*"):
        old.unlink()

    pkg_cache = cache / "pkg"
    pkg_cache.mkdir(parents=True, exist_ok=True)
    state_path = cache / "repack-state.json"
    state: dict[str, Any] = {}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
        except Exception:  # noqa: BLE001
            state = {}
    new_state: dict[str, Any] = {}
    state_lock = __import__("threading").Lock()

    default_mtime = int(os.environ.get("SOURCE_DATE_EPOCH", "") or time.time())

    def do_alpine(pkg: ApkPackage) -> tuple[str, str]:
        ov = config.get("overrides", {}).get(pkg.name, {})
        epoch, pkgver, pkgrel = split_alpine_version(pkg.version)
        arch = {"noarch": "any", "x86_64": "x86_64"}.get(pkg.fields.get("A", "x86_64"), pkg.fields.get("A", "x86_64"))
        fname = pkg_filename(pkg.name, epoch, pkgver, pkgrel, arch)
        mtime = int(pkg.fields.get("t", "") or default_mtime)
        sh = state_hash(pkg, ov, closure.deps.get(f"alpine:{pkg.name}", []))
        cached_pkg = pkg_cache / fname
        up_to_date = (
            cached_pkg.exists() and state.get(pkg.name, {}).get("hash") == sh
            and state.get(pkg.name, {}).get("file") == fname
            and state.get(pkg.name, {}).get("zstd") == args.zstd_level
            and state.get(pkg.name, {}).get("version") == pkg.version
            and state.get(pkg.name, {}).get("repo") == pkg.repo
        )
        if not up_to_date:
            build_alpine_package(pkg, closure, config, cached_pkg, mtime, args.zstd_level)
        with state_lock:
            new_state[pkg.name] = {"hash": sh, "file": fname, "zstd": args.zstd_level,
                                   "version": pkg.version, "repo": pkg.repo}
        return pkg.name, fname

    log(f"repackaging {len(closure.selected)} Alpine packages (zstd -{args.zstd_level})...")
    built_files: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(do_alpine, pkg): pkg for pkg in closure.selected.values()}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            pkg = futs[fut]
            try:
                name, fname = fut.result()
            except Exception as e:  # noqa: BLE001
                warn(f"failed building {pkg.name}-{pkg.version}: {e}")
                for f in futs:
                    f.cancel()
                raise
            shutil.copy2(pkg_cache / fname, out_dir / fname)
            built_files.append(fname)
            done += 1
            if done % 25 == 0 or done == len(futs):
                log(f"built {done}/{len(futs)} Alpine packages")

    # Custom packages
    log(f"building {len(custom)} custom packages...")
    for cname, cpkg in custom.items():
        fname = pkg_filename(cpkg.name, "", cpkg.pkgver, cpkg.pkgrel, cpkg.arch)
        build_custom_package(cpkg, out_dir / fname, default_mtime, args.zstd_level)
        built_files.append(fname)

    # repo-add
    if shutil.which("repo-add") is None:
        raise RuntimeError("repo-add not found (install pacman / pacman-tools)")
    db_path = out_dir / f"{REPO_NAME}.db.tar.gz"
    log("generating pacman database with repo-add...")
    cmd = ["repo-add", "--quiet", str(db_path), *[str(out_dir / f) for f in sorted(built_files)]]
    subprocess.run(cmd, check=True)
    # repo-add creates vimusl.db and vimusl.files symlinks to *.tar.gz.
    # For GitHub release assets we also want plain copies; create a release/
    # staging tree with the database files named exactly as pacman requests.
    release_dir = out_dir.parent / "release"
    if release_dir.exists():
        shutil.rmtree(release_dir)
    release_dir.mkdir(parents=True)
    for f in sorted(built_files):
        shutil.copy2(out_dir / f, release_dir / f)
    for src, dst in [(f"{REPO_NAME}.db.tar.gz", f"{REPO_NAME}.db"),
                     (f"{REPO_NAME}.files.tar.gz", f"{REPO_NAME}.files")]:
        if (out_dir / src).exists():
            shutil.copy2(out_dir / src, release_dir / dst)
    # Also keep symlinks in out_dir (repo-add created them, but ensure).
    for link, target in [(f"{REPO_NAME}.db", f"{REPO_NAME}.db.tar.gz"),
                         (f"{REPO_NAME}.files", f"{REPO_NAME}.files.tar.gz")]:
        p = out_dir / link
        if p.exists() or p.is_symlink():
            p.unlink()
        os.symlink(target, p)

    # Lock file for provenance and reproducibility.
    lock = {
        "generated_by": "scripts/build_repo.py",
        "alpine_branch": index.branch,
        "packages": [
            {"name": pkg.name, "version": pkg.version, "repo": pkg.repo,
             "sha256": sha256_file(apks[pkg.name])}
            for pkg in closure.selected.values()
        ],
    }
    (out_dir / "alpine.lock.json").write_text(json.dumps(lock, indent=2) + "\n")

    state_path.write_text(json.dumps(new_state, indent=2, sort_keys=True) + "\n")
    log(f"done in {time.time() - t_start:.1f}s: {len(closure.selected)} Alpine + {len(custom)} custom packages")
    log(f"repository: {out_dir} ({sum(f.stat().st_size for f in out_dir.glob('*.pkg.tar.*')) / 1048576:.1f} MiB)")
    log(f"release staging: {release_dir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=str(PROJECT_ROOT / "repo" / "x86_64"))
    p.add_argument("--cache", default=str(DEFAULT_CACHE))
    p.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4))
    p.add_argument("--zstd-level", type=int, default=9)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--plan", action="store_true", help="resolve and print the package closure without building")
    args = p.parse_args(argv)
    try:
        return build_repo(args)
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: {e}", file=sys.stderr)
        if os.environ.get("VIMUSL_DEBUG"):
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
