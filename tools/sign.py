#!/usr/bin/env python3
"""Sends unsigned Firefox zips in this folder to Mozilla and swaps each for its signed .xpi.

Talks to Mozilla's add-on service directly, with nothing but Python's own library,
so no third-party code ever handles the key. Needs AMO_API_KEY and AMO_API_SECRET.

Safe to run again: if Mozilla was still reviewing when it gave up, the next run carries on from there.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

API = os.environ.get("AMO_API_URL", "https://addons.mozilla.org/api/v5/addons/")
POLL = float(os.environ.get("AMO_POLL_SECONDS", "10"))
VALIDATION_LIMIT = float(os.environ.get("AMO_VALIDATION_SECONDS", 5 * 60))
APPROVAL_LIMIT = float(os.environ.get("AMO_APPROVAL_SECONDS", 25 * 60))


class Problem(Exception):
    """Something to show the person, without a traceback."""


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def auth_header():
    now = int(time.time())
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    claims = b64(json.dumps({"iss": os.environ["AMO_API_KEY"].strip(), "jti": uuid.uuid4().hex, "iat": now, "exp": now + 60}).encode())
    signature = hmac.new(os.environ["AMO_API_SECRET"].strip().encode(), f"{head}.{claims}".encode(), hashlib.sha256).digest()
    return f"JWT {head}.{claims}.{b64(signature)}"


def explain(body):
    """Mozilla's error as one readable line."""
    try:
        data = json.loads(body)
    except ValueError:
        return body.decode("utf-8", "replace")[:300]
    parts = []

    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            parts.append(value)

    walk(data)
    return " ".join(parts)[:500]


def call(method, url, body=None, content_type=None, missing_ok=False):
    for attempt in range(6):
        request = urllib.request.Request(url, data=body, method=method, headers={"Accept": "application/json", "User-Agent": "one-repo-to-rule-them-all"})
        # Unredirected, so the key's token is never passed on to another site.
        request.add_unredirected_header("Authorization", auth_header())
        if content_type:
            request.add_header("Content-Type", content_type)
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            text = error.read()
            if error.code == 404 and missing_ok:
                return None
            if error.code == 401:
                raise Problem("Mozilla didn't accept the key. Check the AMO_API_KEY and AMO_API_SECRET secrets.") from None
            retry = error.headers.get("Retry-After", "")
            if error.code == 429 and attempt < 5:
                time.sleep(min(int(retry), 600) if retry.isdigit() else 60)
                continue
            # A read can be repeated safely. A submission might have gone through, so it isn't.
            if error.code >= 500 and method == "GET" and attempt < 5:
                time.sleep(POLL)
                continue
            raise Problem(f"Mozilla answered {error.code}: {explain(text)}") from None
        except (urllib.error.URLError, TimeoutError) as error:
            if method == "GET" and attempt < 5:
                time.sleep(POLL)
                continue
            raise Problem(f"Couldn't reach Mozilla: {error}. Run the action again.") from None
    raise Problem("Mozilla kept asking to slow down. Run the action again later.")


def get(path, missing_ok=False):
    data = call("GET", urllib.parse.urljoin(API, path), missing_ok=missing_ok)
    return None if data is None else json.loads(data)


def contents(path):
    """Every file in an extension, for comparing two copies of it."""
    found = {}
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if name.endswith("/") or name.upper().startswith("META-INF/"):  # added by Mozilla when signing
                continue
            data = archive.read(name)
            if name == "manifest.json":  # Mozilla rewrites this with the same data but different formatting
                data = json.dumps(json.loads(data), sort_keys=True).encode()
            found[name] = hashlib.sha256(data).hexdigest()
    return found


def read(path):
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise Problem("This isn't an extension zip. manifest.json has to be at the top level, not inside a folder.") from None
    addon_id = manifest.get("browser_specific_settings", {}).get("gecko", {}).get("id")
    if not addon_id:
        raise Problem("This has no Firefox add-on ID, so it's probably the Chrome version. Upload the -firefox.zip.")
    return addon_id, manifest["version"], manifest["name"]


def upload(path, addon_id, version):
    boundary = uuid.uuid4().hex
    safe = f"{re.sub(r'[^A-Za-z0-9]+', '-', addon_id)}-{version}.zip"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="channel"\r\n\r\nunlisted\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="upload"; filename="{safe}"\r\nContent-Type: application/zip\r\n\r\n'
    ).encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    ticket = json.loads(call("POST", urllib.parse.urljoin(API, "upload/"), body, f"multipart/form-data; boundary={boundary}"))["uuid"]
    print("  Uploaded. Mozilla is checking it.", flush=True)
    deadline = time.monotonic() + VALIDATION_LIMIT
    while True:
        status = get(f"upload/{ticket}/")
        if status["processed"]:
            break
        if time.monotonic() > deadline:
            raise Problem("Mozilla's automatic check is taking too long. Run the action again later.")
        time.sleep(POLL)
    if not status["valid"]:
        messages = (status.get("validation") or {}).get("messages", [])
        errors = [m.get("message", "") for m in messages if m.get("type") == "error"]
        raise Problem(f"Mozilla's automatic check failed: {' '.join(errors) or explain(json.dumps(status.get('validation')).encode())}")
    submission = json.dumps({"version": {"upload": ticket}}).encode()
    call("PUT", urllib.parse.urljoin(API, f"addon/{urllib.parse.quote(addon_id)}/"), submission, "application/json")
    print("  Submitted. Waiting for approval.", flush=True)


def sign(path):
    addon_id, version, name = read(path)
    print(f"{name} {version}", flush=True)
    target = Path(f"{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')}-{version}.xpi")
    for other in Path(".").glob("*.xpi"):
        if read(other)[:2] == (addon_id, version):
            raise Problem(f"{name} {version} is already published here as {other}. Raise the version number, or delete this zip.")

    # "v" makes Mozilla read it as a version number rather than an internal ID.
    where = f"addon/{urllib.parse.quote(addon_id)}/versions/v{urllib.parse.quote(version)}/"
    if get(f"addon/{urllib.parse.quote(addon_id)}/", missing_ok=True) is None:
        raise Problem(f"Mozilla has no add-on with the ID {addon_id}. Submit its first version by hand, using the account this key belongs to.")
    if get(where, missing_ok=True) is None:
        upload(path, addon_id, version)
    else:
        print("  Mozilla already has this version, so picking up from there.", flush=True)

    deadline = time.monotonic() + APPROVAL_LIMIT
    while True:
        found = (get(where, missing_ok=True) or {}).get("file") or {}
        if found.get("status") == "public":
            break
        if found.get("status") == "disabled":
            raise Problem(f"Mozilla rejected or disabled {name} {version}. Check your email or the add-on's page.")
        if time.monotonic() > deadline:
            raise Problem(f"Mozilla is still reviewing {name} {version}. Run this action again once it's approved, and it will pick up from here.")
        time.sleep(POLL)

    link = urllib.parse.urljoin(API, found["url"])
    if urllib.parse.urlsplit(link)[:2] != urllib.parse.urlsplit(API)[:2]:
        raise Problem(f"Mozilla gave an unexpected download address: {link}")
    part = target.with_suffix(".part")
    part.write_bytes(call("GET", link))
    try:
        if read(part)[:2] != (addon_id, version):
            raise Problem("The signed file Mozilla sent back is for something else.")
        if contents(part) != contents(path):
            raise Problem(f"Mozilla already signed a different {name} {version}. Raise the version number and upload it again.")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    path.unlink()
    print(f"  Signed: {target}", flush=True)


def main():
    zips = sorted(Path(".").glob("*.zip"))
    if not zips:
        print("No zips to sign.")
        return
    if not os.environ.get("AMO_API_KEY") or not os.environ.get("AMO_API_SECRET"):
        print("::error::To sign zips, add AMO_API_KEY and AMO_API_SECRET under Settings, Secrets and variables, Actions. Or upload the signed .xpi instead.")
        sys.exit(1)
    failed = False
    for path in zips:
        try:
            sign(path)
        except Problem as problem:
            failed = True
            print(f"::error::{path}: {str(problem).replace(chr(10), ' ')}", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
