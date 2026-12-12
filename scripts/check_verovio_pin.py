#!/usr/bin/env python3
"""Check or update the pinned Verovio browser bundle in camat's web-edition template.

Standard library only. Python's ``verovio`` dependency stays unpinned; this
script only checks/updates the CDN URL + SHA-384 SRI in
``camat/web_edition_template/viewer.js`` and the matching version reference in
``docs/guides/web-edition.md``.

Examples:
  python scripts/check_verovio_pin.py
  python scripts/check_verovio_pin.py --verify-online
  python scripts/check_verovio_pin.py --update 6.4.1 --dry-run
"""
from __future__ import annotations

import argparse
import base64
import binascii
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
VIEWER_JS = ROOT / "camat" / "web_edition_template" / "viewer.js"
GUIDE_MD = ROOT / "docs" / "guides" / "web-edition.md"
NPM_LATEST_URL = "https://registry.npmjs.org/verovio/latest"
JSDELIVR_TEMPLATE = "https://cdn.jsdelivr.net/npm/verovio@{version}/dist/verovio-toolkit-wasm.js"

VEROVIO_URL_RE = re.compile(
    r"(const\s+VEROVIO_URL\s*=\s*['\"])"
    r"(https://cdn\.jsdelivr\.net/npm/verovio@([0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.]+)?)/dist/verovio-toolkit-wasm\.js)"
    r"(['\"];)"
)
VEROVIO_SRI_RE = re.compile(
    r"(const\s+VEROVIO_SRI\s*=\s*['\"])(sha384-[A-Za-z0-9+/=]+)(['\"];)"
)
GUIDE_VEROVIO_RE = re.compile(
    r"(Verovio\s+)([0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.]+)?)(\s+loads\s+from\s+jsDelivr)"
)


@dataclass
class PinStatus:
    viewer_version: str | None
    viewer_url: str | None
    viewer_sri: str | None
    guide_version: str | None
    online_sri: str | None = None
    npm_latest: str | None = None


@dataclass
class ReleaseInfo:
    version: str
    url: str
    sri: str
    npm_latest: str | None = None


def fetch_bytes(url: str, *, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "camat-verovio-pin-check/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def compute_sri(data: bytes) -> str:
    digest = hashlib.sha384(data).digest()
    return "sha384-" + base64.b64encode(digest).decode("ascii")


def validate_sri_format(sri: str | None) -> bool:
    if not sri or not sri.startswith("sha384-"):
        return False
    encoded = sri.removeprefix("sha384-")
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return False
    return len(decoded) == 48


def parse_viewer_pin(text: str) -> tuple[str | None, str | None, str | None]:
    url_m = VEROVIO_URL_RE.search(text)
    sri_m = VEROVIO_SRI_RE.search(text)
    return (
        url_m.group(3) if url_m else None,
        url_m.group(2) if url_m else None,
        sri_m.group(2) if sri_m else None,
    )


def parse_guide_version(text: str) -> str | None:
    match = GUIDE_VEROVIO_RE.search(text)
    return match.group(2) if match else None


def check_offline(
    viewer_path: Path = VIEWER_JS,
    guide_path: Path = GUIDE_MD,
) -> tuple[PinStatus, list[str]]:
    viewer_text = viewer_path.read_text(encoding="utf-8")
    guide_text = guide_path.read_text(encoding="utf-8")
    version, url, sri = parse_viewer_pin(viewer_text)
    guide_version = parse_guide_version(guide_text)
    problems: list[str] = []
    if not version or not url:
        problems.append(f"{viewer_path}: missing or malformed VEROVIO_URL")
    if not validate_sri_format(sri):
        problems.append(f"{viewer_path}: missing or invalid SHA-384 VEROVIO_SRI ({sri!r})")
    if not guide_version:
        problems.append(f"{guide_path}: missing 'Verovio X.Y.Z loads from jsDelivr' reference")
    elif version and guide_version != version:
        problems.append(
            f"version mismatch: {viewer_path.name} pins {version}, {guide_path.name} cites {guide_version}"
        )
    return PinStatus(version, url, sri, guide_version), problems


def resolve_release(target_version: str | None = None, *, fetcher=fetch_bytes) -> ReleaseInfo:
    npm_latest: str | None = None
    if target_version is None:
        npm_meta = json.loads(fetcher(NPM_LATEST_URL).decode("utf-8"))
        npm_latest = str(npm_meta["version"])
        version = npm_latest
    else:
        version = target_version
    url = JSDELIVR_TEMPLATE.format(version=version)
    bundle = fetcher(url)
    if len(bundle) < 1024:
        raise ValueError(f"Unexpectedly small Verovio bundle ({len(bundle)} bytes) from {url}")
    return ReleaseInfo(version=version, url=url, sri=compute_sri(bundle), npm_latest=npm_latest)


def check_online(
    viewer_path: Path = VIEWER_JS,
    guide_path: Path = GUIDE_MD,
    *,
    strict_latest: bool = False,
    fetcher=fetch_bytes,
) -> tuple[PinStatus, list[str]]:
    status, problems = check_offline(viewer_path, guide_path)
    if status.viewer_url:
        bundle = fetcher(status.viewer_url)
        if len(bundle) < 1024:
            problems.append(f"bundle from {status.viewer_url} too small ({len(bundle)} bytes)")
        else:
            status.online_sri = compute_sri(bundle)
            if status.online_sri != status.viewer_sri:
                problems.append(
                    f"SRI mismatch for {status.viewer_url}: "
                    f"pinned {status.viewer_sri}, downloaded {status.online_sri}"
                )
    if strict_latest:
        npm_meta = json.loads(fetcher(NPM_LATEST_URL).decode("utf-8"))
        status.npm_latest = str(npm_meta["version"])
        if status.viewer_version != status.npm_latest:
            problems.append(
                f"pinned Verovio {status.viewer_version} is behind npm latest {status.npm_latest}"
            )
    return status, problems


def patch_viewer_text(text: str, release: ReleaseInfo) -> str:
    updated, n_url = VEROVIO_URL_RE.subn(rf"\g<1>{release.url}\g<4>", text, count=1)
    if n_url != 1:
        raise ValueError("Could not locate VEROVIO_URL in viewer.js")
    updated, n_sri = VEROVIO_SRI_RE.subn(rf"\g<1>{release.sri}\g<3>", updated, count=1)
    if n_sri != 1:
        raise ValueError("Could not locate VEROVIO_SRI in viewer.js")
    return updated


def patch_guide_text(text: str, version: str) -> str:
    updated, count = GUIDE_VEROVIO_RE.subn(rf"\g<1>{version}\g<3>", text, count=1)
    if count != 1:
        raise ValueError("Could not locate Verovio jsDelivr line in web-edition.md")
    return updated


def update_pin(
    target_version: str | None = None,
    *,
    viewer_path: Path = VIEWER_JS,
    guide_path: Path = GUIDE_MD,
    dry_run: bool = False,
    fetcher=fetch_bytes,
) -> tuple[ReleaseInfo, list[Path]]:
    release = resolve_release(target_version, fetcher=fetcher)
    old_viewer = viewer_path.read_text(encoding="utf-8")
    new_viewer = patch_viewer_text(old_viewer, release)
    old_guide = guide_path.read_text(encoding="utf-8")
    new_guide = patch_guide_text(old_guide, release.version)

    updates: list[tuple[Path, str]] = []
    if new_viewer != old_viewer:
        updates.append((viewer_path, new_viewer))
    if new_guide != old_guide:
        updates.append((guide_path, new_guide))
    if not dry_run:
        for path, content in updates:
            path.write_text(content, encoding="utf-8")
    return release, [path for path, _ in updates]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument(
        "--verify-online",
        action="store_true",
        help="Download the pinned jsDelivr bundle and verify its SHA-384 SRI.",
    )
    parser.add_argument(
        "--strict-latest",
        action="store_true",
        help="With --verify-online, also fail if the pinned version lags npm latest.",
    )
    parser.add_argument(
        "--update",
        nargs="?",
        const="latest",
        metavar="VERSION",
        help="Update viewer.js and docs/guides/web-edition.md to VERSION (or npm latest).",
    )
    parser.add_argument("--dry-run", action="store_true", help="With --update, print planned changes only.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.update is not None:
        target = None if args.update == "latest" else args.update
        release, changed = update_pin(target, dry_run=args.dry_run)
        verb = "Would update" if args.dry_run else "Updated"
        print(f"Verovio {release.version}: {release.sri}")
        if changed:
            print(f"{verb}: {', '.join(str(p.relative_to(ROOT)) for p in changed)}")
        else:
            print("Already up to date.")
        return 0

    if args.verify_online:
        status, problems = check_online(strict_latest=args.strict_latest)
    else:
        status, problems = check_offline()

    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        return 2
    mode = "online SRI verified" if args.verify_online else "offline pin OK"
    print(f"Verovio {status.viewer_version} ({mode}): {status.viewer_sri}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
