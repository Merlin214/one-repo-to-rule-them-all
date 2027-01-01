#!/usr/bin/env python3

import hashlib
import json
import os
import re
import urllib.parse
import zipfile
from pathlib import Path


def version_key(version):
    parts = re.split(r"([0-9]+)", version)
    return tuple(
        int(part) if part.isdigit() else part.lower()
        for part in parts
        if part
    )


def read_manifest(package):
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("manifest.json"))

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


def main():
    repository = os.environ.get("GITHUB_REPOSITORY") or "Merlin214/one-repo-to-rule-them-all"
    branch = os.environ.get("GITHUB_REF_NAME") or "main"

    addons = {}
    for package in sorted(Path(".").glob("*.xpi")):
        addon_id, version, strict_min_version = read_manifest(package)
        if not addon_id:
            raise RuntimeError(f"{package}: manifest is missing browser_specific_settings.gecko.id")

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

        addons.setdefault(addon_id, {"updates": []})["updates"].append(entry)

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
