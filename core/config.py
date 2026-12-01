"""Loads API keys and settings from .env or .streamlit/secrets.toml. Keys never live in code."""

import os
import shutil
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SEED_DB = PROJECT_ROOT / "sample_data" / "collection_seed.db"  # starting collection for a fresh copy of the app

load_dotenv(PROJECT_ROOT / ".env")

_SECRETS_FILES = (PROJECT_ROOT / ".streamlit" / "secrets.toml", Path.home() / ".streamlit" / "secrets.toml")


class MissingKeyError(RuntimeError):
    """Raised when a required API key is not set."""


def _setting(name: str) -> str:
    """Looks in the environment / .env first, then Streamlit secrets (if a secrets file exists)."""
    value = os.getenv(name, "").strip()
    if value:
        return value
    if any(p.exists() for p in _SECRETS_FILES):
        try:
            import streamlit as st

            return str(st.secrets.get(name, "")).strip()
        except Exception:
            return ""
    return ""


def get_discogs_token() -> str:
    token = _setting("DISCOGS_TOKEN")
    if not token:
        raise MissingKeyError(
            "DISCOGS_TOKEN is not set. Create a free token at discogs.com → Settings → Developers "
            "→ “Generate new token”, paste it into the .env file (see README.md), then restart the app."
        )
    return token


def get_currency() -> str:
    return (_setting("DISCOGS_CURRENCY") or "USD").upper()


def _seed_fingerprint() -> str:
    st = SEED_DB.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def account_dir() -> Path:
    """Where each account's database lives in the friend edition (VINYL_DATA_DIR overrides it)."""
    override = os.getenv("VINYL_DATA_DIR", "").strip()
    return (Path(override) if override else DATA_DIR) / "users"


def user_db_name(acct: str) -> str:
    """The account's file name in the backup repo."""
    return f"users/{acct}.db"


def current_account() -> str:
    """The signed-in account's id in the friend edition, "" otherwise (see core/accounts.py)."""
    if not is_friend_edition():
        return ""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx() is None:
            return ""
        import streamlit as st

        return st.session_state.get("account_id", "")
    except Exception:
        return ""


def db_path() -> Path:
    """Where the app's data is saved. VINYL_DB_PATH overrides it (the tests use this).

    A fresh copy of the app starts from the sample collection. A copy with no Discogs key (the
    public demo website) is only ever a copy of that sample, so it also reloads it whenever a
    newer sample is uploaded. A copy with a key (your own computer) never has its data replaced.
    """
    acct = current_account()
    if acct:
        return account_dir() / f"{acct}.db"  # the friend edition: this person's own collection
    override = os.getenv("VINYL_DB_PATH", "").strip()
    if override:
        return Path(override)
    path = DATA_DIR / "vinyl_agent.db"
    if not SEED_DB.exists() or is_friend_edition():
        return path  # the friend edition starts with an empty collection
    marker = DATA_DIR / ".seed_version"
    demo = not _setting("DISCOGS_TOKEN")
    current = marker.read_text().strip() if marker.exists() else None
    if not path.exists() or (demo and current != _seed_fingerprint()):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SEED_DB, path)
        marker.write_text(_seed_fingerprint())
    return path


def get_ebay_credentials():
    """(client id, client secret) for eBay's Browse API. Both from one free eBay developer keyset."""
    client_id, secret = _setting("EBAY_CLIENT_ID"), _setting("EBAY_CLIENT_SECRET")
    if not client_id or not secret:
        raise MissingKeyError(
            "eBay keys aren't set, so only Discogs is searched. To add eBay listings, create a free "
            "developer account at developer.ebay.com, make a Production keyset, and put its App ID and "
            "Cert ID in .env as EBAY_CLIENT_ID and EBAY_CLIENT_SECRET (see README.md). Then restart the app."
        )
    return client_id, secret


def get_ebay_zip() -> str:
    """Optional: your ZIP code, so eBay can work out shipping costs to you."""
    return _setting("EBAY_ZIP")


def get_lastfm_key() -> str:
    """Last.fm API key, used for "similar artists" in Discover."""
    key = _setting("LASTFM_API_KEY")
    if not key:
        raise MissingKeyError(
            "LASTFM_API_KEY isn't set, so recommendations are off. Get a free key at "
            "last.fm/api/account/create (any app name; leave the callback URL blank), put the "
            "“API key” in .env as LASTFM_API_KEY, then restart the app."
        )
    return key


def get_spotify_client_id() -> str:
    """Spotify app Client ID (login uses PKCE, so no client secret is needed)."""
    cid = _setting("SPOTIFY_CLIENT_ID")
    if not cid:
        raise MissingKeyError(
            "SPOTIFY_CLIENT_ID isn't set, so Spotify login is off. Create a free app at "
            "developer.spotify.com/dashboard, add the redirect URI " + get_spotify_redirect_uri() +
            ", tick “Web API”, then put its Client ID in .env as SPOTIFY_CLIENT_ID and restart the app."
        )
    return cid


def get_spotify_redirect_uri() -> str:
    """Where Spotify sends you back after logging in. Must match the app's settings on Spotify exactly."""
    return _setting("SPOTIFY_REDIRECT_URI") or "http://127.0.0.1:8501/discover"


def get_musicbrainz_contact() -> str:
    """Optional contact (email or URL) for MusicBrainz's required User-Agent."""
    return _setting("MUSICBRAINZ_CONTACT")


def get_anthropic_key() -> str:
    """Optional, paid: Claude reads listing descriptions and picks recommendations. Empty = free rules only."""
    return _setting("ANTHROPIC_API_KEY")


def get_claude_model() -> str:
    """The model for jobs that need judgment (picking recommendations)."""
    return _setting("CLAUDE_MODEL") or "claude-sonnet-5-5"


def get_claude_fast_model() -> str:
    """The model for bulk reading (grading listing descriptions)."""
    return _setting("CLAUDE_FAST_MODEL") or "claude-haiku-5-5"


def claude_in_daily_check() -> bool:
    """Whether the unattended daily check may spend Claude credit. Off unless CLAUDE_DAILY_CHECK=1."""
    return _setting("CLAUDE_DAILY_CHECK").lower() in ("1", "true", "yes", "on")


def show_collection_total() -> bool:
    """Whether My Collection shows the whole collection's total value and its chart.

    Off by default: each record still shows its own value. Set SHOW_COLLECTION_TOTAL=1 to show it.
    """
    return _setting("SHOW_COLLECTION_TOTAL").lower() in ("1", "true", "yes", "on")


def is_friend_edition() -> bool:
    """VINYL_EDITION=friend: a copy for someone else. Starts empty, adds records from photos and videos."""
    return _setting("VINYL_EDITION").lower() == "friend"


def get_app_passcode() -> str:
    """APP_PASSCODE: if set, the app asks for it before showing anything (for a copy on the web)."""
    return _setting("APP_PASSCODE")


def get_claude_budget() -> float:
    """CLAUDE_BUDGET_USD: Claude stops being used once this much has been spent on this copy (in the friend
    edition, by all accounts together). 0 or unset = no cap."""
    try:
        return max(0.0, float(_setting("CLAUDE_BUDGET_USD") or 0))
    except ValueError:
        return 0.0
