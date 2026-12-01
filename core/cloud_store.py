"""Keeps each account's database in a private GitHub repo, so collections survive restarts.

Streamlit Community Cloud wipes the app's files whenever it restarts or goes to sleep. In the friend
edition every signed-in account has its own SQLite file (data/users/<id>.db). This module downloads
that file when someone signs in, and uploads it again a couple of seconds after anything changes.

Settings (Streamlit secrets or .env):
  DATA_REPO        e.g. "mcrask26/vinyl-agent-data" (a private repo you create, empty is fine)
  DATA_REPO_TOKEN  a fine-grained GitHub token with Contents: read and write on that repo only

Without them nothing is uploaded (fine on your own computer, where files don't disappear).
"""

import base64
import threading
from pathlib import Path

import requests

from core.config import _setting

API = "https://api.github.com"
UPLOAD_DELAY = 2.0  # seconds to wait for more changes before uploading

_lock = threading.Lock()
_timers: dict[str, threading.Timer] = {}
_sha: dict[str, str] = {}  # GitHub's version id of each file, needed to replace it


def enabled() -> bool:
    return bool(_setting("DATA_REPO") and _setting("DATA_REPO_TOKEN"))


def _headers(raw: bool = False) -> dict:
    return {
        "Authorization": f"Bearer {_setting('DATA_REPO_TOKEN')}",
        "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _url(name: str) -> str:
    return f"{API}/repos/{_setting('DATA_REPO')}/contents/{name}"


def download(name: str, dest: Path) -> bool:
    """Copies the saved file into dest. False if there isn't one yet (a new account)."""
    if not enabled():
        return False
    meta = requests.get(_url(name), headers=_headers(), timeout=30)
    if meta.status_code == 404:
        return False
    meta.raise_for_status()
    _sha[name] = meta.json()["sha"]
    raw = requests.get(_url(name), headers=_headers(raw=True), timeout=60)
    raw.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".download")
    tmp.write_bytes(raw.content)
    tmp.replace(dest)
    return True


def upload_now(name: str, src: Path) -> None:
    if not enabled() or not src.exists():
        return
    body = {"message": f"Save {name}", "content": base64.b64encode(src.read_bytes()).decode()}
    for _ in range(2):  # a second try if our idea of the file's version was out of date
        if name in _sha:
            body["sha"] = _sha[name]
        resp = requests.put(_url(name), headers=_headers(), json=body, timeout=60)
        if resp.status_code in (409, 422) and "sha" in resp.text.lower():
            meta = requests.get(_url(name), headers=_headers(), timeout=30)
            if meta.ok:
                _sha[name] = meta.json()["sha"]
                continue
        resp.raise_for_status()
        _sha[name] = resp.json()["content"]["sha"]
        return


def _run_upload(name: str, src: Path) -> None:
    with _lock:
        _timers.pop(name, None)
    try:
        upload_now(name, src)
    except Exception as exc:  # never crash the app over a failed save; it retries on the next change
        print(f"cloud_store: couldn't save {name}: {exc}")


def schedule_upload(name: str, src: Path) -> None:
    """Uploads src a moment from now, folding many quick changes into one upload."""
    if not enabled():
        return
    with _lock:
        old = _timers.get(name)
        if old:
            old.cancel()
        timer = threading.Timer(UPLOAD_DELAY, _run_upload, args=(name, src))
        timer.daemon = False  # let a pending save finish
        _timers[name] = timer
        timer.start()
