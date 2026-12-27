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
import shlex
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
from urllib.parse import unquote, urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE = PROJECT_ROOT / ".cache"
ALPINE_MIRROR = "https://dl-cdn.alpinelinux.org/alpine"
REPO_NAME = "vimusl"
SCRIPT_VERSION = 6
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
    branch_override: str | None = None

    @property
    def branch(self) -> str:
        return self.branch_override or self.index.branch_for(self.repo)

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
        return f"{ALPINE_MIRROR}/{self.branch}/{self.repo}/{self.index.arch}/{self.name}-{self.version}.apk"


def override_source_package(pkg: ApkPackage, ov: dict[str, Any]) -> ApkPackage:
    """Return the alpine package whose payload this override repackages."""
    source_name = ov.get("source_package")
    if not source_name:
        return pkg
    source_pkg = pkg.index.packages.get(str(source_name))
    if source_pkg is None:
        raise RuntimeError(f"{pkg.name}: source_package {source_name!r} is unknown")
    return source_pkg


def override_package_version(pkg: ApkPackage, ov: dict[str, Any]) -> str:
    version = str(ov.get("version_override") or pkg.version)
    if ov.get("epoch") and not re.match(r"^\d+:", version):
        version = f"{ov['epoch']}:{version}"
    return version


def effective_override(config: dict[str, Any], name: str) -> dict[str, Any]:
    ov = dict(config.get("overrides", {}).get(name, {}))
    if name in set(config.get("epochs", {}).get("packages", [])):
        ov["epoch"] = 1
    return ov


class AlpineIndex:
    def __init__(self, cache: Path, branch: str, repos: list[str], arch: str = "x86_64", offline: bool = False,
                 repo_branches: dict[str, str] | None = None,
                 pinned_branch: str | None = None, pinned_packages: list[str] | None = None):
        self.cache = cache
        self.branch = branch
        self.repos = repos
        self.arch = arch
        self.offline = offline
        self.repo_branches = dict(repo_branches or {})
        self.pinned_branch = pinned_branch
        self.pinned_packages = list(pinned_packages or [])
        self.packages: dict[str, ApkPackage] = {}
        self.providers: dict[str, list[ApkPackage]] = defaultdict(list)
        self._load()

    def branch_for(self, repo: str) -> str:
        return self.repo_branches.get(repo, self.branch)

    def _index_path(self, repo: str) -> Path:
        return self.cache / "index" / self.branch_for(repo) / repo / self.arch / "APKINDEX"

    def _load(self) -> None:
        for repo in self.repos:
            idx = self._index_path(repo)
            if not idx.exists():
                branch = self.branch_for(repo)
                tarball = self.cache / "index" / branch / repo / self.arch / "APKINDEX.tar.gz"
                fetch(f"{ALPINE_MIRROR}/{branch}/{repo}/{self.arch}/APKINDEX.tar.gz", tarball, self.offline)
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
        if self.pinned_branch and self.pinned_packages:
            # Stable Alpine branches (for example v3.25) have no testing repo.
            pinned_repos = [r for r in self.repos if r != "testing"]
            pinned_index = AlpineIndex(self.cache, self.pinned_branch, pinned_repos, self.arch, self.offline)
            replaced = 0
            for name in self.pinned_packages:
                old = pinned_index.packages.get(name)
                if old is None:
                    raise RuntimeError(f"pinned package {name!r} not found in {self.pinned_branch}")
                self.packages[name] = ApkPackage(old.name, old.version, old.repo, old.fields, self,
                                                 branch_override=self.pinned_branch)
                replaced += 1
            log(f"pinned {replaced} packages from {self.pinned_branch}")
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
    deps: dict[str, list[str]]  # key: "alpine:<name>", "custom:<name>" or "external:<name>"
    resolutions: list[dict[str, Any]]
    ambiguous: list[dict[str, Any]]
    external: dict[str, dict[str, Any]] = field(default_factory=dict)
    extra_only: list[str] = field(default_factory=list)
    extra2_only: list[str] = field(default_factory=list)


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
        self.external_names: set[str] = set(config.get("external", {}).keys())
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
        if key in self.external_names:
            return ResolvedDep("external", key, raw_token)
        if key in self.virtuals:
            return ResolvedDep("custom", self.virtuals[key], raw_token)
        # Prefer a custom package that provides this name/virtual.
        if key in self.custom_providers:
            return ResolvedDep("custom", sorted(self.custom_providers[key])[0], raw_token)
        if key in self.alpine_aliases:
            alias = self.alpine_aliases[key]
            if alias in self.custom:
                return ResolvedDep("custom", alias, raw_token)
            if alias in self.external_names:
                return ResolvedDep("external", alias, raw_token)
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
        source_pkg = override_source_package(pkg, ov)
        remove = set(ov.get("remove_depends", []))
        result: list[ResolvedDep] = []
        for raw in source_pkg.raw_depends:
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
    external: dict[str, dict[str, Any]] = dict(config.get("external", {}))
    queue: deque[ApkPackage] = deque()

    def add_resolved(res: ResolvedDep, requester: str) -> None:
        if res.kind == "alpine" and res.name not in selected:
            pkg = index.packages[res.name]
            selected[pkg.name] = pkg
            queue.append(pkg)

    extra_custom_roots = set(config.get("extra_packages", {}).get("custom", []))
    missing_extra_custom = sorted(extra_custom_roots - set(custom))
    if missing_extra_custom:
        raise RuntimeError(f"unknown extra custom packages: {missing_extra_custom}")
    extra2_custom_roots = set(config.get("extra_packages2", {}).get("custom", []))
    missing_extra2_custom = sorted(extra2_custom_roots - set(custom))
    if missing_extra2_custom:
        raise RuntimeError(f"unknown extra2 custom packages: {missing_extra2_custom}")
    overlap_custom = sorted(extra_custom_roots & extra2_custom_roots)
    if overlap_custom:
        raise RuntimeError(f"custom packages listed in both extra_packages and extra_packages2: {overlap_custom}")

    # Custom packages are all included in the repository.  Base custom
    # packages seed the Alpine closure; extra and extra2 custom packages are
    # resolved in their own stages below so their dependencies stay in the
    # corresponding overflow release.
    for cname, cpkg in custom.items():
        if cname in extra_custom_roots or cname in extra2_custom_roots:
            continue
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

    # External packages (Arch / VSX kernels and headers) are also always
    # included; resolve their dependencies into the same closure.  External
    # packages flagged with extra=true stay in the extra repository stage, so
    # their Alpine dependencies do not pull optional packages into the primary
    # release closure or the installer cache bundle.
    base_external = {k: v for k, v in external.items() if not v.get("extra")}
    extra_external = {k: v for k, v in external.items() if v.get("extra")}
    for ename, epkg in base_external.items():
        resolved_deps = []
        for raw in epkg.get("depends", []):
            res = resolver.resolve(raw, f"external:{ename}")
            if res is None:
                continue
            if res.kind == "external" and res.name == ename:
                raise RuntimeError(f"external package {ename} depends on itself")
            resolved_deps.append(res.name)
            add_resolved(res, f"external:{ename}")
            resolver.resolutions.append({"requester": f"external:{ename}", "raw": raw, "resolved": f"{res.kind}:{res.name}"})
        deps[f"external:{ename}"] = sorted(dict.fromkeys(resolved_deps))

    while queue:
        pkg = queue.popleft()
        d = resolver.overridden_depends(pkg)
        deps[f"alpine:{pkg.name}"] = d
        for name in d:
            if name in custom or name in external:
                continue
            if name not in selected:
                if name not in index.packages:
                    raise RuntimeError(f"{pkg.name}: dependency {name} is not an Alpine package")
                selected[name] = index.packages[name]
                queue.append(selected[name])

    # Extra application packages are seeded as repository roots but are not
    # pulled into the base/desktop install closure.  They are published in the
    # v1-extra repository and excluded from the installer cache bundle.
    base_selected = set(selected)
    extra_roots = list(config.get("extra_packages", {}).get("roots", []))
    resolver.selected = set(selected)
    for cname in sorted(extra_custom_roots):
        cpkg = custom[cname]
        resolved_deps = []
        for raw in cpkg.depends:
            res = resolver.resolve(raw, f"custom:{cname}")
            if res is None:
                continue
            if res.name == cname:
                raise RuntimeError(f"custom package {cname} depends on itself")
            resolved_deps.append(res.name)
            resolver.resolutions.append({"requester": f"custom:{cname}", "raw": raw, "resolved": f"{res.kind}:{res.name}"})
            if res.kind == "alpine":
                pkg = index.packages[res.name]
                if res.name not in selected:
                    selected[res.name] = pkg
                    resolver.selected.add(res.name)
                    queue.append(pkg)
        deps[f"custom:{cname}"] = sorted(dict.fromkeys(resolved_deps))
    for root in extra_roots:
        res = resolver.resolve(root, f"extra:{root}")
        if res is None:
            raise RuntimeError(f"invalid extra_packages root {root!r}")
        resolver.resolutions.append({"requester": f"extra:{root}", "raw": root,
                                     "resolved": f"{res.kind}:{res.name}"})
        if res.kind == "alpine":
            pkg = index.packages[res.name]
            if res.name not in selected:
                selected[res.name] = pkg
                resolver.selected.add(res.name)
                queue.append(pkg)
    for ename, epkg in extra_external.items():
        resolved_deps = []
        for raw in epkg.get("depends", []):
            res = resolver.resolve(raw, f"external:{ename}")
            if res is None:
                continue
            if res.kind == "external" and res.name == ename:
                raise RuntimeError(f"external package {ename} depends on itself")
            resolved_deps.append(res.name)
            resolver.resolutions.append({"requester": f"external:{ename}", "raw": raw,
                                         "resolved": f"{res.kind}:{res.name}"})
            if res.kind == "alpine":
                pkg = index.packages[res.name]
                if res.name not in selected:
                    selected[res.name] = pkg
                    resolver.selected.add(res.name)
                    queue.append(pkg)
        deps[f"external:{ename}"] = sorted(dict.fromkeys(resolved_deps))
    while queue:
        pkg = queue.popleft()
        d = resolver.overridden_depends(pkg)
        deps[f"alpine:{pkg.name}"] = d
        for name in d:
            if name in custom or name in external:
                continue
            if name not in selected:
                if name not in index.packages:
                    raise RuntimeError(f"{pkg.name}: dependency {name} is not an Alpine package")
                selected[name] = index.packages[name]
                resolver.selected.add(name)
                queue.append(selected[name])
    extra_only = sorted(set(selected) - base_selected)

    # Second optional overflow stage (v1-extra2): LXDE, Ptyxis and other new
    # optional packages that do not fit in the 1000-asset v1-extra release.
    extra_selected = set(selected)
    for cname in sorted(extra2_custom_roots):
        cpkg = custom[cname]
        resolved_deps = []
        for raw in cpkg.depends:
            res = resolver.resolve(raw, f"custom:{cname}")
            if res is None:
                continue
            if res.name == cname:
                raise RuntimeError(f"custom package {cname} depends on itself")
            resolved_deps.append(res.name)
            resolver.resolutions.append({"requester": f"custom:{cname}", "raw": raw,
                                         "resolved": f"{res.kind}:{res.name}"})
            if res.kind == "alpine":
                pkg = index.packages[res.name]
                if res.name not in selected:
                    selected[res.name] = pkg
                    resolver.selected.add(res.name)
                    queue.append(pkg)
        deps[f"custom:{cname}"] = sorted(dict.fromkeys(resolved_deps))
    extra2_roots = list(config.get("extra_packages2", {}).get("roots", []))
    for root in extra2_roots:
        res = resolver.resolve(root, f"extra2:{root}")
        if res is None:
            raise RuntimeError(f"invalid extra_packages2 root {root!r}")
        resolver.resolutions.append({"requester": f"extra2:{root}", "raw": root,
                                     "resolved": f"{res.kind}:{res.name}"})
        if res.kind == "alpine":
            pkg = index.packages[res.name]
            if res.name not in selected:
                selected[res.name] = pkg
                resolver.selected.add(res.name)
                queue.append(pkg)
    while queue:
        pkg = queue.popleft()
        d = resolver.overridden_depends(pkg)
        deps[f"alpine:{pkg.name}"] = d
        for name in d:
            if name in custom or name in external:
                continue
            if name not in selected:
                if name not in index.packages:
                    raise RuntimeError(f"{pkg.name}: dependency {name} is not an Alpine package")
                selected[name] = index.packages[name]
                resolver.selected.add(name)
                queue.append(selected[name])
    extra2_only = sorted(set(selected) - extra_selected)

    def known(name: str) -> bool:
        return name in custom or name in selected or name in external

    # Validate custom and external dependencies are custom, external or selected Alpine.
    for cname in custom:
        for name in deps[f"custom:{cname}"]:
            if not known(name):
                raise RuntimeError(f"custom:{cname}: dependency {name} missing from closure")
    for ename in external:
        for name in deps[f"external:{ename}"]:
            if not known(name):
                raise RuntimeError(f"external:{ename}: dependency {name} missing from closure")

    # Validate all Alpine deps exist in selected/custom/external.
    for key, dlist in deps.items():
        if not key.startswith("alpine:"):
            continue
        for name in dlist:
            if not known(name):
                raise RuntimeError(f"{key}: dependency {name} missing from closure")

    # Keep only resolution log entries for selected, custom or external packages.
    def included(requester: str) -> bool:
        kind, name = requester.split(":", 1)
        return (kind in ("custom", "external") or name in selected)
    resolutions = [r for r in resolver.resolutions if included(r["requester"])]
    ambiguous = [a for a in resolver.ambiguous if included(a["requester"])]
    ambiguous.sort(key=lambda a: (a["requester"], a["dep"]))
    return Closure(custom=custom, selected=dict(sorted(selected.items())), deps=deps,
                   resolutions=resolutions, ambiguous=ambiguous, external=external,
                   extra_only=extra_only, extra2_only=extra2_only)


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
    # Arch package filenames do not include the epoch; it lives in .PKGINFO
    # and the sync database version.
    ver = f"{pkgver}-{pkgrel}"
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


def extract_apk(apk: Path, stage: Path, owners: dict[str, tuple[str, str]]) -> dict[str, str]:
    """Extract an APK into stage; return hidden Alpine scripts/metadata.

    Also records archive owner/group names for entries not owned by root:root.
    pacman/libalpm extracts files numerically and ignores tar uname/gname, so
    build_alpine_package restores those ownerships in the generated post-install
    scriptlet (Alpine packages use this for service-user dirs and setgid tools).
    """
    scripts: dict[str, str] = {}
    pending_hardlinks: list[tuple[str, str]] = []
    dir_modes: dict[Path, int] = {}
    def record_owner(rel: PurePosixPath, m: tarfile.TarInfo) -> None:
        if m.uname == "root" and m.gname == "root" and m.uid == 0 and m.gid == 0:
            return
        if m.uname in ("", None) and m.gname in ("", None) and m.uid == 0 and m.gid == 0:
            return
        owner = m.uname or str(m.uid)
        group = m.gname or str(m.gid)
        if owner == "root" and group == "root":
            return
        owners[str(rel)] = (owner, group)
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
                record_owner(rel, m)
            elif m.isfile():
                record_owner(rel, m)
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
                record_owner(rel, m)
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


def repaired_alpine_script(scripts: dict[str, str], pkgname: str,
                           installed: set[str] | None = None) -> dict[str, str]:
    """Patch Alpine-specific commands that do not exist in a pacman system."""
    fixed: dict[str, str] = {}
    installed = installed or set()

    def apk_installed(match: re.Match[str]) -> str:
        # apk info -e<flags> PKG tests whether PKG is installed.  Map the
        # check onto the vimusl closure instead of querying apk-tools.
        return "true" if match.group(1) in installed else "false"

    for key, body in scripts.items():
        if key in SCRIPT_EPOCH:
            # Alpine packages occasionally compare versions against a hard-coded
            # old release or query installed packages using apk-tools.  These
            # conditions are only upgrade notices/migrations; make them false.
            body = re.sub(r"\$\(apk version -t [^)]*\)", "false", body)
            body = re.sub(
                r"\bapk info -e[A-Za-z]*\s+([A-Za-z0-9_.+~-]+)(?:\s*>\s*/dev/null)?",
                apk_installed,
                body,
            )
        if "apk " in body:
            lines = [ln.strip() for ln in body.splitlines()
                     if not ln.strip().startswith("#") and "apk " in ln]
            for ln in lines:
                warn(f"{pkgname}: {key} references apk: {ln[:120]}")
        fixed[key] = body
    return fixed


def install_alpine_trigger(stage: Path, pkgname: str, scripts: dict[str, str]) -> None:
    """Translate an Alpine .trigger + PKGINFO triggers list into a pacman hook."""
    trigger = scripts.get(".trigger")
    pkginfo = scripts.get(".PKGINFO", "")
    if not trigger:
        return
    paths: list[str] = []
    for line in pkginfo.splitlines():
        if line.startswith("triggers ="):
            paths.extend(line.split("=", 1)[1].split())
    if not paths:
        return
    base = Path("usr/share/vimusl/triggers")
    trigger_rel = base / f"{pkgname}.trigger"
    run_rel = base / f"{pkgname}.run"
    hook_rel = Path("usr/share/libalpm/hooks") / f"70-vimusl-{pkgname}.hook"
    trigger_path = stage / trigger_rel
    trigger_path.parent.mkdir(parents=True, exist_ok=True)
    trigger_path.write_text(trigger)
    os.chmod(trigger_path, 0o755)
    quoted = " ".join(shlex.quote(p) for p in paths)
    runner = f"""#!/bin/sh
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/lib/vimusl/bin
export PATH
set --
for pattern in {quoted}; do
    for p in $pattern; do
        [ -e "$p" ] && set -- "$@" "$p"
    done
done
[ "$#" -gt 0 ] || exit 0
exec /{trigger_rel} "$@"
"""
    run_path = stage / run_rel
    run_path.write_text(runner)
    os.chmod(run_path, 0o755)
    targets = []
    seen = set()
    for p in paths:
        t = p.lstrip("/")
        if not t.endswith("*"):
            t = t.rstrip("/") + "/*"
        if t not in seen:
            seen.add(t)
            targets.append(t)
    hook_lines = ["[Trigger]", "Operation = Install", "Operation = Upgrade", "Operation = Remove", "Type = Path"]
    for t in targets:
        hook_lines.append(f"Target = {t}")
    hook_lines += ["", "[Action]", f"Description = vimusl {pkgname} trigger", "When = PostTransaction",
                   f"Exec = /{run_rel}"]
    hook_path = stage / hook_rel
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    hook_path.write_text("\n".join(hook_lines) + "\n")
    os.chmod(hook_path, 0o644)
    log(f"  {pkgname}: installed trigger hook for {len(paths)} path pattern(s)")


def build_alpine_package(pkg: ApkPackage, closure: Closure, config: dict[str, Any], out_path: Path,
                         mtime: int, zstd_level: int) -> None:
    ov = effective_override(config, pkg.name)
    tmp_parent = Path(tempfile.mkdtemp(prefix=f"vimusl-{pkg.name}-"))
    stage = tmp_parent / "stage"
    stage.mkdir()
    src_pkg = override_source_package(pkg, ov)
    try:
        apk_path = (pkg.index.cache / "apk" / src_pkg.branch / src_pkg.repo / pkg.index.arch
                    / f"{src_pkg.name}-{src_pkg.version}.apk")
        owners: dict[str, tuple[str, str]] = {}
        scripts = extract_apk(apk_path, stage, owners)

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

        # Replace exact text snippets in upstream text files if requested.
        for rel, replacements in ov.get("file_replace", {}).items():
            target = stage / safe_relpath(rel)
            if not target.is_file():
                raise RuntimeError(f"{pkg.name}: cannot replace text in missing file {rel}")
            data = target.read_text()
            for old, new in replacements:
                count = data.count(old)
                if count != 1:
                    raise RuntimeError(f"{pkg.name}: expected exactly one occurrence of {old!r} in {rel}, found {count}")
                data = data.replace(old, new)
            target.write_text(data)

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
        installed_names = set(closure.selected) | set(closure.custom) | set(closure.external)
        scripts = repaired_alpine_script(scripts, pkg.name, installed_names)
        if not ov.get("drop_triggers"):
            install_alpine_trigger(stage, pkg.name, scripts)
        script_append = dict(ov.get("script_append") or {})
        owner_lines: list[str] = []
        if ov.get("skip_ownership_script"):
            owners = {}
        for rel, (owner, group) in sorted(owners.items()):
            target_path = stage / safe_relpath(rel)
            if target_path.is_symlink() or not target_path.exists():
                continue
            try:
                mode = target_path.lstat().st_mode & 0o7777
            except OSError:
                continue
            qpath = shlex.quote("/" + rel)
            owner_lines.append(
                f"chown {shlex.quote(owner + ':' + group)} {qpath} 2>/dev/null || true")
            owner_lines.append(f"chmod {mode:o} {qpath} 2>/dev/null || true")
        if owner_lines:
            block = "\n".join(owner_lines)
            for func in ("post_install", "post_upgrade"):
                current = str(script_append.get(func, "")).strip("\n")
                script_append[func] = (current + "\n\n" + block) if current else block
            log(f"  {pkg.name}: preserving ownership for {len(owners)} path(s) in post-install")
        install = wrap_install_script(scripts, script_append)

        epoch, pkgver, pkgrel = split_alpine_version(override_package_version(pkg, ov))
        arch = {"noarch": "any", "x86_64": "x86_64"}.get(src_pkg.fields.get("A", "x86_64"), src_pkg.fields.get("A", "x86_64"))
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
        for token in src_pkg.raw_provides:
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
            f"pkgdesc = {sanitize_desc(src_pkg.fields.get('T', ''))}",
            f"url = {src_pkg.fields.get('U', '')}",
            f"builddate = {mtime}",
            "packager = vimusl <https://github.com/realv1sta/vimusl>",
            f"size = {installed_size}",
            f"arch = {arch}",
        ]
        for lic in src_pkg.fields.get("L", "").split():
            pkginfo_lines.append(f"license = {lic}")
        for d in deps:
            pkginfo_lines.append(f"depend = {d}")
        for prov in provides:
            pkginfo_lines.append(f"provides = {prov}")
        for c in ov.get("add_conflicts", []):
            pkginfo_lines.append(f"conflict = {c}")
        for r in ov.get("add_replaces", []):
            pkginfo_lines.append(f"replaces = {r}")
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
# External packages (Arch Linux kernel, VSX kernel and their headers)
# ---------------------------------------------------------------------------

def parse_pkginfo(text: str) -> dict[str, list[str]]:
    """Parse a pacman .PKGINFO file into a multi-value field map."""
    fields: dict[str, list[str]] = defaultdict(list)
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        fields[key.strip()].append(value.strip())
    return fields


def first_field(fields: dict[str, list[str]], key: str, default: str = "") -> str:
    values = fields.get(key)
    return values[0] if values else default


def read_pkginfo_from_archive(path: Path) -> dict[str, list[str]]:
    proc = subprocess.run(["bsdtar", "-xOf", str(path), ".PKGINFO"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(f"cannot read .PKGINFO from {path}: {proc.stderr.decode(errors='replace')}")
    return parse_pkginfo(proc.stdout.decode("utf-8", errors="replace"))


def external_cache_filename(entry: dict[str, Any]) -> str:
    if entry.get("filename"):
        return str(entry["filename"])
    parsed = urlparse(str(entry.get("source", "")))
    name = PurePosixPath(unquote(parsed.path)).name
    if not name:
        raise RuntimeError(f"cannot derive cache filename for external source {entry.get('source')!r}")
    return name


def fetch_external_source(name: str, entry: dict[str, Any], cache: Path, offline: bool) -> Path:
    """Download/verify an external package archive into the cache."""
    dest = cache / "external" / external_cache_filename(entry)
    expected = str(entry.get("sha256", "")).lower()
    source = str(entry.get("source", ""))
    if source.startswith(("http://", "https://")):
        if not dest.exists() or dest.stat().st_size == 0:
            fetch(source, dest, offline)
    else:
        src = Path(source)
        if not src.is_absolute():
            src = PROJECT_ROOT / src
        if not src.exists():
            raise RuntimeError(f"external source for {name} does not exist: {src}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or sha256_file(dest) != sha256_file(src):
            shutil.copy2(src, dest)
    actual = sha256_file(dest)
    if expected and actual != expected:
        raise RuntimeError(f"sha256 mismatch for external package {name} ({dest}): expected {expected}, got {actual}")
    return dest


def extract_arch_package(src: Path, stage: Path) -> dict[str, list[str]]:
    stage.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(["bsdtar", "-xf", str(src), "-C", str(stage), "--no-same-owner"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(f"bsdtar failed extracting {src}: {proc.stderr.decode(errors='replace')}")
    pkginfo_path = stage / ".PKGINFO"
    meta = parse_pkginfo(pkginfo_path.read_text(encoding="utf-8", errors="replace"))
    # Drop Arch package metadata; vimusl writes its own .PKGINFO/.MTREE/.INSTALL.
    for entry in list(stage.iterdir()):
        if entry.name.startswith("."):
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
    return meta


def remove_stage_path(stage: Path, rel: str) -> None:
    p = stage / safe_relpath(rel)
    if p.is_symlink() or p.is_file():
        p.unlink()
    elif p.is_dir():
        shutil.rmtree(p)


def remove_stage_pattern(stage: Path, pattern: str) -> None:
    matches = [m for m in stage.glob(pattern) if m.exists() or m.is_symlink()]
    matches.sort(key=lambda m: len(m.parts), reverse=True)
    for p in matches:
        if p.is_symlink() or p.is_file():
            p.unlink()
        elif p.is_dir():
            shutil.rmtree(p)


def remove_empty_dirs(stage: Path) -> None:
    for root, _dirs, _files in os.walk(stage, topdown=False):
        rootp = Path(root)
        if rootp == stage or rootp.is_symlink():
            continue
        try:
            if not any(rootp.iterdir()):
                rootp.rmdir()
        except OSError:
            pass


def install_musl_kernel_tools(stage: Path, name: str, entry: dict[str, Any], cache: Path,
                               offline: bool) -> None:
    """Replace removed glibc header tools with musl-built kernel tools.

    Alpine's linux-lts-dev package ships the host tools built against musl.
    The tools are configuration/version tolerant enough for both the Arch
    7.3.11 kernel and VSX 7.3.8; the rest of the headers tree (including the
    C sources) stays from the matching kernel package.
    """
    source = entry.get("musl_tools_source")
    if not source:
        return
    tools_entry = {
        "source": str(source),
        "sha256": str(entry.get("musl_tools_sha256", "")),
        "filename": str(entry.get("musl_tools_filename") or "musl-kernel-tools.apk"),
    }
    archive = fetch_external_source(name, tools_entry, cache, offline)
    src_prefix = str(entry.get("musl_tools_from", "")).strip("/")
    dst_prefix = str(entry.get("musl_tools_to", "")).strip("/")
    if not src_prefix or not dst_prefix:
        raise RuntimeError(f"{name}: musl_tools_from and musl_tools_to are required")
    copied = 0
    for rel in entry.get("musl_tools", []):
        rel = str(rel).lstrip("/")
        src_member = f"{src_prefix}/{rel}"
        proc = subprocess.run(["bsdtar", "-xOf", str(archive), src_member],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if proc.returncode != 0:
            raise RuntimeError(f"{name}: missing {src_member} in {archive}")
        dest = stage / safe_relpath(f"{dst_prefix}/{rel}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() or dest.is_symlink():
            dest.unlink()
        dest.write_bytes(proc.stdout)
        os.chmod(dest, 0o755)
        copied += 1
    log(f"  {name}: installed {copied} musl-built kernel tool(s) from {archive.name}")


def strip_glibc_tools(stage: Path, pkgname: str) -> None:
    """Remove glibc userland ELF tools from kernel headers.

    Header packages ship prebuilt host tools (fixdep, modpost, objtool, ...).
    Arch builds these against glibc, so they cannot run on a musl target.  The
    corresponding .c sources remain in the headers tree; the kernel build
    system rebuilds them with the target compiler when modules are built.
    """
    readelf = shutil.which("readelf")
    if readelf is None:
        raise RuntimeError("readelf not found (install binutils) to inspect external headers")
    removed: list[str] = []
    for root, _dirs, files in os.walk(stage):
        for fname in files:
            p = Path(root) / fname
            if p.is_symlink() or not p.is_file():
                continue
            try:
                with open(p, "rb") as fh:
                    if fh.read(4) != b"\x7fELF":
                        continue
            except OSError:
                continue
            interp = subprocess.run([readelf, "-lW", str(p)], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL).stdout
            remove = b"Requesting program interpreter" in interp
            if not remove:
                dyn = subprocess.run([readelf, "-dW", str(p)], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL).stdout
                remove = b"Shared library: [libc.so.6]" in dyn
            if remove:
                p.unlink()
                removed.append(str(p.relative_to(stage)))
    if removed:
        log(f"  {pkgname}: removed {len(removed)} glibc-built ELF tool(s)")
    remove_empty_dirs(stage)


def collect_stage_files(stage: Path) -> tuple[list[tuple[str, Path, int]], list[tuple[str, str]],
                                             list[tuple[str, int]], list[str], int]:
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
                warn(f"skipping non-regular file {rel}")
    return files, symlinks, dirs, sorted(backup), installed_size


def write_stage_package(stage: Path, out_path: Path, pkginfo: str, install: str | None,
                        mtime: int, zstd_level: int, files: list[tuple[str, Path, int]],
                        symlinks: list[tuple[str, str]], dirs: list[tuple[str, int]]) -> None:
    mtree = make_mtree(stage, mtime)
    raw = tempfile.NamedTemporaryFile(prefix="vimusl-ext-", suffix=".tar", delete=False)
    raw_path = Path(raw.name)
    raw.close()
    try:
        with tarfile.open(raw_path, "w", format=tarfile.PAX_FORMAT) as tf:
            add_bytes(tf, ".PKGINFO", pkginfo.encode(), 0o644, mtime)
            if mtree is not None:
                add_bytes(tf, ".MTREE", mtree, 0o644, mtime)
            if install is not None:
                add_bytes(tf, ".INSTALL", install.encode(), 0o755, mtime)
            for rel, mode in dirs:
                add_dir(tf, rel, mode, mtime)
            for rel, p, mode in files:
                with open(p, "rb") as fh:
                    tf.addfile(tarinfo(rel, mode=mode, size=p.stat().st_size, mtime=mtime), fh)
            for rel, target in sorted(symlinks):
                add_symlink(tf, rel, target, mtime)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(compress_zstd(raw_path.read_bytes(), zstd_level))
    finally:
        raw_path.unlink(missing_ok=True)


def build_external_package(name: str, entry: dict[str, Any], source_path: Path,
                           source_meta: dict[str, list[str]], out_path: Path,
                           mtime: int, zstd_level: int, cache: Path, offline: bool) -> None:
    tmp_parent = Path(tempfile.mkdtemp(prefix=f"vimusl-ext-{name}-"))
    stage = tmp_parent / "stage"
    try:
        extract_arch_package(source_path, stage)

        for pattern in entry.get("exclude_paths", []):
            remove_stage_pattern(stage, str(pattern))

        for src_rel, dst_rel in entry.get("move_paths", {}).items():
            sp = stage / safe_relpath(str(src_rel))
            dp = stage / safe_relpath(str(dst_rel))
            if not (sp.exists() or sp.is_symlink()):
                raise RuntimeError(f"{name}: cannot move missing path {src_rel}")
            dp.parent.mkdir(parents=True, exist_ok=True)
            if dp.exists() or dp.is_symlink():
                remove_stage_path(stage, str(dst_rel))
            sp.rename(dp)

        for src_rel, dst_rel in entry.get("copy_paths", {}).items():
            sp = stage / safe_relpath(str(src_rel))
            dp = stage / safe_relpath(str(dst_rel))
            if not (sp.exists() or sp.is_symlink()):
                raise RuntimeError(f"{name}: cannot copy missing path {src_rel}")
            dp.parent.mkdir(parents=True, exist_ok=True)
            if dp.exists() or dp.is_symlink():
                remove_stage_path(stage, str(dst_rel))
            if sp.is_dir() and not sp.is_symlink():
                shutil.copytree(sp, dp, symlinks=True)
            elif sp.is_symlink():
                os.symlink(os.readlink(sp), dp)
            else:
                shutil.copy2(sp, dp)

        for rel in entry.get("remove_paths", []):
            remove_stage_path(stage, str(rel))

        for rel, content in entry.get("write_files", {}).items():
            p = stage / safe_relpath(str(rel))
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists() or p.is_symlink():
                if p.is_dir() and not p.is_symlink():
                    shutil.rmtree(p)
                else:
                    p.unlink()
            p.write_text(str(content), encoding="utf-8")
            os.chmod(p, 0o644)

        for rel, target in entry.get("symlinks", {}).items():
            p = stage / safe_relpath(str(rel))
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists() or p.is_symlink():
                if p.is_dir() and not p.is_symlink():
                    shutil.rmtree(p)
                else:
                    p.unlink()
            os.symlink(str(target), p)

        if entry.get("strip_glibc_tools"):
            strip_glibc_tools(stage, name)
            install_musl_kernel_tools(stage, name, entry, cache, offline)

        depmod_kernel = entry.get("run_depmod")
        if depmod_kernel:
            kver = str(depmod_kernel)
            moddir = stage / "lib" / "modules" / kver
            if not moddir.is_dir():
                raise RuntimeError(f"{name}: cannot run depmod, missing {moddir.relative_to(stage)}")
            depmod = shutil.which("depmod")
            if depmod is None:
                raise RuntimeError("depmod not found (install kmod) to build external kernel modules index")
            proc = subprocess.run([depmod, "-b", str(stage), kver], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if proc.returncode != 0:
                raise RuntimeError(f"depmod failed for {name}: {proc.stderr.decode(errors='replace')}")

        remove_empty_dirs(stage)

        files, symlinks, dirs, backup, installed_size = collect_stage_files(stage)
        version = str(entry.get("version") or first_field(source_meta, "pkgver"))
        desc = str(entry.get("desc") or first_field(source_meta, "pkgdesc"))
        url = str(entry.get("url") or first_field(source_meta, "url"))
        licenses = list(entry.get("license", source_meta.get("license", [])))
        depends = list(entry.get("depends", []))
        provides = list(entry.get("provides", []))
        conflicts = list(entry.get("conflicts", []))
        replaces = list(entry.get("replaces", []))
        optdepends = list(entry.get("optdepends", []))
        arch = str(entry.get("arch", "x86_64"))

        pkginfo_lines = [
            f"pkgname = {name}",
            f"pkgbase = {name}",
            f"pkgver = {version}",
            f"pkgdesc = {sanitize_desc(desc)}",
            f"url = {url}",
            f"builddate = {mtime}",
            "packager = vimusl <https://github.com/realv1sta/vimusl>",
            f"size = {installed_size}",
            f"arch = {arch}",
        ]
        for lic in licenses:
            pkginfo_lines.append(f"license = {lic}")
        for d in depends:
            pkginfo_lines.append(f"depend = {d}")
        for prov in provides:
            pkginfo_lines.append(f"provides = {prov}")
        for c in conflicts:
            pkginfo_lines.append(f"conflict = {c}")
        for r in replaces:
            pkginfo_lines.append(f"replaces = {r}")
        for o in optdepends:
            pkginfo_lines.append(f"optdepend = {o}")
        for b in backup:
            pkginfo_lines.append(f"backup = {b}")
        pkginfo = "\n".join(pkginfo_lines) + "\n\n"

        install = wrap_install_script({}, entry.get("script_append"))
        write_stage_package(stage, out_path, pkginfo, install, mtime, zstd_level,
                            files, symlinks, dirs)
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)


def external_state_hash(entry: dict[str, Any], source_sha: str) -> str:
    h = hashlib.sha256()
    h.update(f"script-v{SCRIPT_VERSION}".encode())
    h.update(json.dumps(entry, sort_keys=True, default=str).encode())
    h.update(source_sha.encode())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Multilib (32-bit compatibility) packages
# ---------------------------------------------------------------------------

MULTILIB_SCRIPT_VERSION = 1
MULTILIB_LOADERS = {"lib/ld-musl-i386.so.1", "lib/ld-linux.so.2"}


def multilib_prefix(config: dict[str, Any]) -> str:
    return str(config.get("multilib", {}).get("prefix", "lib32-"))


def resolve_multilib_dep(index: AlpineIndex, raw: str, selected: set[str]) -> str | None:
    """Resolve an Alpine x86 dependency for the multilib closure.

    File-path and command dependencies refer to host tools/scripts which are
    intentionally stripped from lib32-* packages; all library sonames resolve
    to their provider package.
    """
    if not raw or raw.startswith(("!", "pc:", "/")):
        return None
    if raw.startswith("cmd:"):
        return None
    if raw.startswith("so:"):
        key = raw.split("=", 1)[0]
        cands = index.candidates(key)
        if not cands:
            return None
        chosen = next((c for c in cands if c.name in selected), cands[0])
        return chosen.name
    key = dep_base_name(raw)
    if not key:
        return None
    if key in index.packages:
        return key
    cands = index.candidates(key)
    if not cands:
        return None
    chosen = next((c for c in cands if c.name in selected), cands[0])
    return chosen.name


def compute_multilib_closure(index: AlpineIndex, config: dict[str, Any]) -> tuple[dict[str, ApkPackage], dict[str, list[str]]]:
    selected: dict[str, ApkPackage] = {}
    deps: dict[str, list[str]] = {}
    queue: deque[ApkPackage] = deque()
    unresolved: list[tuple[str, str]] = []

    def add(name: str) -> None:
        if name not in selected and name in index.packages:
            selected[name] = index.packages[name]
            queue.append(index.packages[name])

    for root in config.get("multilib", {}).get("roots", []):
        res = resolve_multilib_dep(index, str(root), set(selected))
        if res is None:
            if root in index.packages:
                res = root
            else:
                raise RuntimeError(f"multilib root {root!r} is not an Alpine x86 package")
        add(res)
    while queue:
        pkg = queue.popleft()
        resolved: list[str] = []
        for raw in pkg.raw_depends:
            name = resolve_multilib_dep(index, raw, set(selected))
            if name is None:
                if raw.startswith(("so:", "cmd:")) or not raw.startswith(("!", "pc:", "/")):
                    # A missing library provider is rare in edge but possible
                    # during a rebuild; surface it instead of silently making a
                    # broken package.
                    if not raw.startswith(("!", "pc:", "/")):
                        unresolved.append((pkg.name, raw))
                continue
            if name not in resolved:
                resolved.append(name)
            add(name)
        deps[pkg.name] = sorted(resolved)
    if unresolved:
        details = ", ".join(f"{p}:{d}" for p, d in unresolved[:8])
        raise RuntimeError(f"unresolved multilib dependencies: {details}")
    return dict(sorted(selected.items())), deps


def multilib_apk_has_payload(apk: Path) -> bool:
    with tarfile.open(apk, "r:*") as tf:
        for m in tf.getmembers():
            name = m.name
            while name.startswith("./"):
                name = name[2:]
            if m.isdir():
                continue
            if not (name.startswith("usr/lib/") or name.startswith("lib/")):
                continue
            if name in MULTILIB_LOADERS or m.isfile() or m.issym() or m.islnk():
                return True
    return False


def relocate_multilib_stage(raw: Path, reloc: Path, pkgname: str) -> None:
    """Move an extracted x86 Alpine package into /usr/lib32 + loader paths."""
    reloc.mkdir(parents=True, exist_ok=True)

    def entries(base: Path):
        for e in sorted(os.scandir(base), key=lambda x: x.name):
            yield e
            if e.is_dir(follow_symlinks=False):
                yield from entries(Path(e.path))

    for e in entries(raw):
        src = Path(e.path)
        rel = src.relative_to(raw).as_posix()
        is_dir = e.is_dir(follow_symlinks=False)
        if rel in MULTILIB_LOADERS:
            dest_rel = rel
        elif rel.startswith("usr/lib/"):
            dest_rel = "usr/lib32/" + rel[len("usr/lib/"):]
        elif rel.startswith("lib/"):
            dest_rel = "usr/lib32/" + rel[len("lib/"):]
        else:
            continue
        if is_dir:
            if rel == "lib":
                continue
            (reloc / dest_rel).mkdir(parents=True, exist_ok=True)
            continue
        dest = reloc / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() or dest.is_symlink():
            raise RuntimeError(f"{pkgname}: multilib relocation collision at {dest_rel}")
        if src.is_symlink():
            target = os.readlink(src)
            if dest_rel.startswith("usr/lib32/"):
                if target.startswith("/usr/lib/"):
                    target = "/usr/lib32/" + target[len("/usr/lib/"):]
                elif target.startswith("/lib/") and target[len("/lib/"):] in ("ld-musl-i386.so.1", "ld-linux.so.2"):
                    pass
                elif rel.startswith("lib/") and "/" not in target and target in ("ld-musl-i386.so.1", "ld-linux.so.2"):
                    target = "/lib/" + target
            os.symlink(target, dest)
        else:
            shutil.move(str(src), str(dest))

    # gcompat's loader stub hard-codes /lib/libgcompat.so.0 and would collide
    # with the 64-bit gcompat package.  Keep the unique /lib/ld-linux.so.2
    # loader but point it at /usr/lib32/compat.so (same byte length).
    if pkgname == "gcompat":
        loader = reloc / "lib/ld-linux.so.2"
        data = loader.read_bytes()
        old = b"/lib/libgcompat.so.0 \0"
        new = b"/usr/lib32/compat.so \0"
        if len(old) != len(new) or data.count(old) != 1:
            raise RuntimeError("gcompat loader: unexpected hard-coded path")
        loader.write_bytes(data.replace(old, new))
        compat = reloc / "usr/lib32/compat.so"
        if compat.exists() or compat.is_symlink():
            compat.unlink()
        os.symlink("libgcompat.so.0", compat)

    if pkgname == "musl":
        path_file = reloc / "etc/ld-musl-i386.path"
        path_file.parent.mkdir(parents=True, exist_ok=True)
        path_file.write_text("/usr/lib32:/usr/local/lib32\n")

    # Drop empty directories left behind by relocation (none should remain in
    # the kept tree, but nested empty directories can occur in odd packages).
    for root, dirs, _files in os.walk(reloc, topdown=False):
        for d in dirs:
            p = Path(root) / d
            if p.is_dir() and not p.is_symlink() and not any(p.iterdir()):
                p.rmdir()


def multilib_state_hash(pkg: ApkPackage, deps: list[str], config: dict[str, Any]) -> str:
    h = hashlib.sha256()
    h.update(f"multilib-v{MULTILIB_SCRIPT_VERSION}".encode())
    h.update(pkg.name.encode())
    h.update(pkg.version.encode())
    h.update(pkg.repo.encode())
    h.update(pkg.branch.encode())
    ml = config.get("multilib", {})
    h.update(json.dumps({
        "prefix": ml.get("prefix", "lib32-"),
        "libdir": ml.get("libdir", "usr/lib32"),
        "deps": deps,
    }, sort_keys=True).encode())
    return h.hexdigest()


def build_multilib_package(pkg: ApkPackage, deps: list[str], config: dict[str, Any],
                           out_path: Path, mtime: int, zstd_level: int) -> None:
    ml = config.get("multilib", {})
    prefix = str(ml.get("prefix", "lib32-"))
    out_name = f"{prefix}{pkg.name}"
    apk_path = pkg.index.cache / "apk" / pkg.branch / pkg.repo / pkg.index.arch / f"{pkg.name}-{pkg.version}.apk"
    tmp_parent = Path(tempfile.mkdtemp(prefix=f"vimusl-ml-{pkg.name}-"))
    raw = tmp_parent / "raw"
    reloc = tmp_parent / "stage"
    raw.mkdir()
    try:
        owners: dict[str, tuple[str, str]] = {}
        extract_apk(apk_path, raw, owners)
        relocate_multilib_stage(raw, reloc, pkg.name)
        files, symlinks, dirs, backup, installed_size = collect_stage_files(reloc)
        if not files and not symlinks:
            raise RuntimeError(f"{out_name}: no library payload left after relocation")
        epoch, pkgver, pkgrel = split_alpine_version(pkg.version)
        desc = sanitize_desc(pkg.fields.get("T", ""))
        pkginfo_lines = [
            f"pkgname = {out_name}",
            f"pkgbase = {out_name}",
            f"pkgver = {arch_version(epoch, pkgver, pkgrel)}",
            f"pkgdesc = 32-bit {desc}",
            f"url = {pkg.fields.get('U', '')}",
            f"builddate = {mtime}",
            "packager = vimusl <https://github.com/realv1sta/vimusl>",
            f"size = {installed_size}",
            "arch = x86_64",
        ]
        for lic in pkg.fields.get("L", "").split():
            pkginfo_lines.append(f"license = {lic}")
        for d in deps:
            pkginfo_lines.append(f"depend = {prefix}{d}")
        for b in backup:
            pkginfo_lines.append(f"backup = {b}")
        pkginfo = "\n".join(pkginfo_lines) + "\n\n"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_stage_package(reloc, out_path, pkginfo, None, mtime, zstd_level,
                            files, symlinks, dirs)
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)


def build_multilib_meta(ml: dict[str, Any], kept_roots: list[str], out_path: Path,
                        mtime: int, zstd_level: int) -> str:
    meta = ml.get("meta") or {}
    name = str(meta.get("name", "vimusl-multilib"))
    version = str(meta.get("version", "1-1"))
    pkgver, pkgrel = (version.rsplit("-", 1) + ["1"])[:2]
    prefix = str(ml.get("prefix", "lib32-"))
    deps = [prefix + r for r in kept_roots]
    pkginfo = "\n".join([
        f"pkgname = {name}",
        f"pkgbase = {name}",
        f"pkgver = {pkgver}-{pkgrel}",
        f"pkgdesc = {sanitize_desc(str(meta.get('desc', 'vimusl 32-bit multilib runtime')))}",
        "url = https://github.com/realv1sta/vimusl",
        f"builddate = {mtime}",
        "packager = vimusl <https://github.com/realv1sta/vimusl>",
        "size = 0",
        "arch = any",
        "license = MIT",
        *[f"depend = {d}" for d in deps],
        "",
    ])
    tmp = Path(tempfile.mkdtemp(prefix="vimusl-ml-meta-"))
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_stage_package(tmp, out_path, pkginfo, None, mtime, zstd_level, [], [], [])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return name


def build_multilib(project: Path, cache: Path, out_dir: Path, config: dict[str, Any],
                   args: argparse.Namespace, default_mtime: int) -> dict[str, Any]:
    ml = config.get("multilib")
    if not ml:
        return {}
    log("computing 32-bit multilib closure...")
    index = AlpineIndex(cache, str(ml.get("branch", "edge")),
                        list(ml.get("repos", ["main", "community"])),
                        arch=str(ml.get("arch", "x86")), offline=args.offline)
    selected, deps_by_src = compute_multilib_closure(index, config)
    log(f"multilib: {len(selected)} Alpine x86 packages in closure")

    # Download all selected APKs first so we can drop data-only packages
    # (binaries/docs/locales are intentionally not shipped in lib32-*).
    def fetch_one(pkg: ApkPackage) -> str:
        dest = cache / "apk" / pkg.branch / pkg.repo / pkg.index.arch / f"{pkg.name}-{pkg.version}.apk"
        fetch(pkg.url, dest, args.offline)
        return pkg.name

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = [ex.submit(fetch_one, p) for p in selected.values()]
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            fut.result()
            done += 1
            if done % 25 == 0 or done == len(futs):
                log(f"multilib: downloaded {done}/{len(futs)} APKs")

    kept: dict[str, ApkPackage] = {}
    for name, pkg in selected.items():
        apk_path = cache / "apk" / pkg.branch / pkg.repo / pkg.index.arch / f"{pkg.name}-{pkg.version}.apk"
        if multilib_apk_has_payload(apk_path):
            kept[name] = pkg
        else:
            log(f"  multilib: skipping data/binary-only package {name}")
    # Keep dependency graph closed over kept packages and translate names.
    prefix = multilib_prefix(config)
    built_deps: dict[str, list[str]] = {}
    changed = True
    while changed:
        changed = False
        for name in list(kept):
            wanted = [d for d in deps_by_src.get(name, []) if d in kept]
            missing = [d for d in deps_by_src.get(name, []) if d not in selected]
            if missing:
                raise RuntimeError(f"{name}: dependency disappeared from multilib closure: {missing}")
            if wanted != deps_by_src.get(name, []):
                deps_by_src[name] = wanted
                changed = True
            built_deps[name] = wanted

    pkg_cache = cache / "pkg"
    pkg_cache.mkdir(parents=True, exist_ok=True)
    state_path = cache / "repack-state-multilib.json"
    state: dict[str, Any] = {}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
        except Exception:
            state = {}
    new_state: dict[str, Any] = {}

    def do_one(name: str) -> tuple[str, str]:
        pkg = kept[name]
        epoch, pkgver, pkgrel = split_alpine_version(pkg.version)
        fname = pkg_filename(f"{prefix}{name}", epoch, pkgver, pkgrel, "x86_64")
        mtime = int(pkg.fields.get("t", "") or default_mtime)
        sh = multilib_state_hash(pkg, built_deps.get(name, []), config)
        cached_pkg = pkg_cache / fname
        up_to_date = (
            cached_pkg.exists() and state.get(name, {}).get("hash") == sh
            and state.get(name, {}).get("file") == fname
            and state.get(name, {}).get("zstd") == args.zstd_level
        )
        if not up_to_date:
            build_multilib_package(pkg, built_deps.get(name, []), config, cached_pkg, mtime, args.zstd_level)
        new_state[name] = {"hash": sh, "file": fname, "zstd": args.zstd_level,
                           "version": pkg.version, "repo": pkg.repo}
        return f"{prefix}{name}", fname

    log(f"building {len(kept)} lib32 packages...")
    manifest_pkgs: dict[str, dict[str, str]] = {}
    built_files: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(do_one, name): name for name in kept}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            out_name, fname = fut.result()
            shutil.copy2(pkg_cache / fname, out_dir / fname)
            source = kept[futs[fut]]
            manifest_pkgs[out_name] = {
                "source": source.name, "version": source.version,
                "repo": source.repo, "file": fname,
            }
            built_files.append(fname)
            done += 1
            if done % 25 == 0 or done == len(futs):
                log(f"multilib: built {done}/{len(futs)} packages")

    # Build the multilib meta package from configured roots, skipping any
    # root that was filtered out for having no library payload.
    kept_roots = []
    for root in ml.get("roots", []):
        if root in kept and root not in kept_roots:
            kept_roots.append(root)
    meta = ml.get("meta") or {}
    if meta:
        meta_name = str(meta.get("name", "vimusl-multilib"))
        meta_ver = str(meta.get("version", "1-1"))
        mv, mr = meta_ver.rsplit("-", 1)
        fname = pkg_filename(meta_name, "", mv, mr, "any")
        build_multilib_meta(ml, kept_roots, out_dir / fname, default_mtime, args.zstd_level)
        manifest_pkgs[meta_name] = {"source": "", "version": meta_ver, "repo": "multilib-meta", "file": fname}
        built_files.append(fname)

    # Local multilib database (split_release.py regenerates the release copy).
    db_tmp = out_dir / "vimusl-multilib.db.tar.gz"
    for old in (db_tmp, out_dir / "vimusl-multilib.files.tar.gz",
                out_dir / "vimusl-multilib.db", out_dir / "vimusl-multilib.files"):
        if old.exists() or old.is_symlink():
            old.unlink()
    if shutil.which("repo-add") is None:
        raise RuntimeError("repo-add not found (install pacman / pacman-tools)")
    subprocess.run(["repo-add", "--quiet", str(db_tmp), *[str(out_dir / f) for f in sorted(built_files)]], check=True)
    for link, target in [("vimusl-multilib.db", "vimusl-multilib.db.tar.gz"),
                         ("vimusl-multilib.files", "vimusl-multilib.files.tar.gz")]:
        p = out_dir / link
        if p.exists() or p.is_symlink():
            p.unlink()
        os.symlink(target, p)

    manifest = {
        "prefix": prefix,
        "libdir": str(ml.get("libdir", "usr/lib32")),
        "source_arch": str(ml.get("arch", "x86")),
        "meta": str(meta.get("name", "")) if meta else "",
        "packages": dict(sorted(manifest_pkgs.items())),
        "kept_roots": kept_roots,
    }
    info_dir = project / "build"
    info_dir.mkdir(exist_ok=True)
    (info_dir / "multilib.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    state_path.write_text(json.dumps(new_state, indent=2, sort_keys=True) + "\n")
    log(f"multilib: {len(manifest_pkgs)} packages built in {out_dir}")
    return manifest


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def download_apks(closure: Closure, cache: Path, jobs: int, offline: bool,
                  extra_packages: list[ApkPackage] | None = None) -> dict[str, Path]:
    def one(pkg: ApkPackage) -> tuple[str, Path]:
        dest = cache / "apk" / pkg.branch / pkg.repo / pkg.index.arch / f"{pkg.name}-{pkg.version}.apk"
        fetch(pkg.url, dest, offline)
        return pkg.name, dest

    packages: dict[str, ApkPackage] = {p.name: p for p in closure.selected.values()}
    for pkg in extra_packages or []:
        packages.setdefault(pkg.name, pkg)
    result: dict[str, Path] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        futs = {ex.submit(one, pkg): pkg for pkg in packages.values()}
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


def state_hash(pkg: ApkPackage, ov: dict[str, Any], deps: list[str],
               source_version: str | None = None) -> str:
    h = hashlib.sha256()
    h.update(f"script-v{SCRIPT_VERSION}".encode())
    h.update(pkg.name.encode())
    h.update(pkg.version.encode())
    h.update((source_version or "").encode())
    h.update(pkg.repo.encode())
    h.update(pkg.branch.encode())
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
                        offline=args.offline, repo_branches=a.get("repo_branches", {}),
                        pinned_branch=a.get("pinned_branch"), pinned_packages=a.get("pinned_packages", []))
    closure = compute_closure(index, custom, config)

    # Reports
    build_info_dir = project / "build"
    build_info_dir.mkdir(exist_ok=True)
    (build_info_dir / "closure.json").write_text(json.dumps({
        "alpine": {n: {"version": override_package_version(p, effective_override(config, n)),
                       "source_version": p.version, "repo": p.repo, "branch": p.branch}
                   for n, p in closure.selected.items()},
        "custom": {n: p.version for n, p in closure.custom.items()},
        "external": {n: {"version": e.get("version", ""), "source": e.get("source", "")}
                     for n, e in closure.external.items()},
        "extra_only": closure.extra_only,
        "extra2_only": closure.extra2_only,
        "deps": closure.deps,
        "ambiguous": closure.ambiguous,
    }, indent=2, sort_keys=True) + "\n")
    log(f"closure: {len(closure.selected)} Alpine packages + {len(closure.custom)} custom + "
        f"{len(closure.external)} external packages")
    if closure.ambiguous:
        log(f"{len(closure.ambiguous)} virtual dependencies needed provider selection (see build/closure.json)")
    if args.plan:
        log("plan only: closure computed; not downloading or building packages")
        return 0

    t_start = time.time()
    source_packages: list[ApkPackage] = []
    for pname, ov in config.get("overrides", {}).items():
        source_name = ov.get("source_package")
        if not source_name:
            continue
        source_pkg = index.packages.get(str(source_name))
        if source_pkg is None:
            raise RuntimeError(f"overrides.{pname}: unknown source_package {source_name!r}")
        if source_pkg.name not in closure.selected:
            source_packages.append(source_pkg)
    apks = download_apks(closure, cache, args.jobs, args.offline, source_packages)
    external_sources: dict[str, tuple[Path, dict[str, list[str]], str]] = {}
    for ename, entry in closure.external.items():
        src_path = fetch_external_source(ename, entry, cache, args.offline)
        src_meta = read_pkginfo_from_archive(src_path)
        src_sha = sha256_file(src_path)
        external_sources[ename] = (src_path, src_meta, src_sha)
    if closure.external:
        log(f"fetched {len(closure.external)} external packages")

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
        ov = effective_override(config, pkg.name)
        src_pkg = override_source_package(pkg, ov)
        version = override_package_version(pkg, ov)
        epoch, pkgver, pkgrel = split_alpine_version(version)
        arch = {"noarch": "any", "x86_64": "x86_64"}.get(src_pkg.fields.get("A", "x86_64"), src_pkg.fields.get("A", "x86_64"))
        fname = pkg_filename(pkg.name, epoch, pkgver, pkgrel, arch)
        mtime = int(src_pkg.fields.get("t", "") or pkg.fields.get("t", "") or default_mtime)
        sh = state_hash(pkg, ov, closure.deps.get(f"alpine:{pkg.name}", []), src_pkg.version)
        cached_pkg = pkg_cache / fname
        up_to_date = (
            cached_pkg.exists() and state.get(pkg.name, {}).get("hash") == sh
            and state.get(pkg.name, {}).get("file") == fname
            and state.get(pkg.name, {}).get("zstd") == args.zstd_level
            and state.get(pkg.name, {}).get("version") == version
            and state.get(pkg.name, {}).get("repo") == pkg.repo
        )
        if not up_to_date:
            build_alpine_package(pkg, closure, config, cached_pkg, mtime, args.zstd_level)
        with state_lock:
            new_state[pkg.name] = {"hash": sh, "file": fname, "zstd": args.zstd_level,
                                   "version": version, "repo": pkg.repo}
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

    # External kernel/header packages
    log(f"building {len(closure.external)} external packages...")
    for ename, entry in closure.external.items():
        src_path, src_meta, src_sha = external_sources[ename]
        version = str(entry.get("version") or first_field(src_meta, "pkgver"))
        arch = str(entry.get("arch", "x86_64"))
        fname = f"{ename}-{version}-{arch}.pkg.tar.zst"
        cached_pkg = pkg_cache / fname
        sh = external_state_hash(entry, src_sha)
        up_to_date = (
            cached_pkg.exists() and state.get(ename, {}).get("hash") == sh
            and state.get(ename, {}).get("file") == fname
            and state.get(ename, {}).get("zstd") == args.zstd_level
            and state.get(ename, {}).get("version") == version
            and state.get(ename, {}).get("repo") == "external"
        )
        if not up_to_date:
            if entry.get("prebuilt"):
                if first_field(src_meta, "pkgname", "") != ename:
                    raise RuntimeError(f"prebuilt source for {ename} contains {src_meta!r}")
                cached_pkg.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_path, cached_pkg)
            else:
                build_external_package(ename, entry, src_path, src_meta, cached_pkg,
                                       default_mtime, args.zstd_level, cache, args.offline)
        new_state[ename] = {"hash": sh, "file": fname, "zstd": args.zstd_level,
                            "version": version, "repo": "external"}
        shutil.copy2(cached_pkg, out_dir / fname)
        built_files.append(fname)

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
        "external": [
            {"name": ename, "version": str(entry.get("version") or first_field(external_sources[ename][1], "pkgver")),
             "source": entry.get("source", ""), "sha256": external_sources[ename][2]}
            for ename, entry in closure.external.items()
        ],
    }
    (out_dir / "alpine.lock.json").write_text(json.dumps(lock, indent=2) + "\n")

    state_path.write_text(json.dumps(new_state, indent=2, sort_keys=True) + "\n")
    if config.get("multilib"):
        build_multilib(project, cache, out_dir, config, args, default_mtime)
    log(f"done in {time.time() - t_start:.1f}s: {len(closure.selected)} Alpine + {len(custom)} custom + "
        f"{len(closure.external)} external packages")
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
