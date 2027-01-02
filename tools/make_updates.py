#!/usr/bin/env python3
"""Writes updates.json from the signed add-ons in this folder, and deletes all but the newest versions of each."""

import hashlib
import json
import os
import re
import sys
import urllib.parse
import zipfile
from pathlib import Path

# The newest, and the one before it: to go back to by hand, and for browsers that read the list just before it changed.
KEEP = 2


def version_key(version):
    # Tag each part so a number is never compared with text: Firefox allows versions like 1.8.0b1.
    parts = re.split(r"([0-9]+)", version)
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in parts
        if part
    )


def stop(message):
    # The ::error:: form shows the message at the top of the run on GitHub.
    print(f"::error::{message}")
    sys.exit(1)


def read_manifest(package):
    try:
        with zipfile.ZipFile(package) as archive:
            names = {name.lower() for name in archive.namelist()}
            manifest = json.loads(archive.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, ValueError):
        stop(f"{package} isn't a working extension file. Delete it and upload it again.")

    # Mozilla adds these files when it signs an add-on.
    if not names & {"meta-inf/mozilla.rsa", "meta-inf/cose.sig"}:
        stop(f"{package} isn't signed. Delete it, then upload the .xpi you downloaded from Mozilla.")

    gecko = manifest.get("browser_specific_settings", {}).get("gecko", {})
    return (
        gecko.get("id"),
        manifest["version"],
        gecko.get("strict_min_version"),
    )


def sha256(package):
    digest = hashlib.sha256()
    with package.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_entry(package, version, strict_min_version, repository, branch):
    entry = {
        "version": version,
        "update_link": (
            "https://raw.githubusercontent.com/"
            f"{repository}/{urllib.parse.quote(branch, safe='')}/"
            f"{urllib.parse.quote(package.name)}"
        ),
        "update_hash": f"sha256:{sha256(package)}",
    }
    if strict_min_version:
        entry["applications"] = {
            "gecko": {"strict_min_version": strict_min_version}
        }
    return entry


def main():
    repository = os.environ.get("GITHUB_REPOSITORY") or "Merlin214/one-repo-to-rule-them-all"
    branch = os.environ.get("GITHUB_REF_NAME") or "main"

    packages = {}
    for package in sorted(Path(".").glob("*.xpi")):
        addon_id, version, strict_min_version = read_manifest(package)
        if not addon_id:
            raise RuntimeError(f"{package}: manifest is missing browser_specific_settings.gecko.id")

        packages.setdefault(addon_id, []).append((version_key(version), package, version, strict_min_version))

    # Only now that every file turned out to be readable is anything deleted.
    addons = {}
    for addon_id, found in packages.items():
        newest = sorted({key for key, *_ in found}, reverse=True)[:KEEP]
        for key, package, version, strict_min_version in found:
            if key not in newest:
                package.unlink()
                print(f"Removed {package} ({addon_id} {version}).")
                continue
            addons.setdefault(addon_id, {"updates": []})["updates"].append(make_entry(package, version, strict_min_version, repository, branch))

    for addon in addons.values():
        addon["updates"].sort(
            key=lambda entry: version_key(entry["version"]),
            reverse=True,
        )

    output = {"addons": dict(sorted(addons.items()))}
    Path("updates.json").write_text(
        json.dumps(output, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
