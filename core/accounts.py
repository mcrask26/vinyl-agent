"""Accounts for the friend edition: sign in with Google, and each account gets its own collection.

Streamlit's built-in sign-in (st.login) handles Google. We only ever use the email address it gives
us, turned into a random-looking id, so the saved files don't show anyone's email. Each account's
data lives in data/users/<id>.db and is backed up to a private GitHub repo (see core/cloud_store.py).

For testing on your own computer without Google, set VINYL_DEV_USER=someone@example.com.
"""

import hashlib
import json
import os
import threading

import streamlit as st

from core import cloud_store
from core.config import account_dir, user_db_name

SHARED_USAGE = "claude_usage_all.json"  # Claude spending across every account, for the budget
_usage_lock = threading.Lock()
_usage_loaded = False


def account_id(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:20]


def login_configured() -> bool:
    try:
        return "auth" in st.secrets
    except Exception:
        return False


def current_email() -> str:
    """The signed-in person's email, or "" if nobody is signed in."""
    dev = os.getenv("VINYL_DEV_USER", "").strip()
    if dev:
        return dev
    try:
        if st.user.is_logged_in:
            return (st.user.get("email") or "").strip()
    except Exception:
        pass
    return ""


def is_dev_user() -> bool:
    return bool(os.getenv("VINYL_DEV_USER", "").strip())


def sign_in_page() -> None:
    st.title("Vinyl Agent")
    st.write("Upload photos or videos of your records, and the agent works out what each one is worth, "
             "finds fair prices on records you want, and suggests what to listen to next. It never buys anything.")
    st.write("Sign in to start your own collection. Only you can see it.")
    if login_configured():
        st.button("Sign in with Google", type="primary", icon=":material/login:", on_click=st.login,
                  args=("google",))
    else:
        st.error("Sign-in isn't set up on this copy yet.")


def open_account(email: str) -> None:
    """Points the app at this person's own database, fetching their saved copy if needed."""
    acct = account_id(email)
    if st.session_state.get("account_id") == acct:
        return
    path = account_dir() / f"{acct}.db"
    if not path.exists():
        try:
            cloud_store.download(user_db_name(acct), path)
        except Exception:
            # Don't start an empty collection: it would be saved over the real one.
            st.error("Couldn't load your collection just now. Refresh the page in a minute to try again.")
            st.stop()
    st.session_state["account_id"] = acct
    st.session_state["account_email"] = email


def sign_out() -> None:
    for key in ("account_id", "account_email"):
        st.session_state.pop(key, None)
    st.logout()


# ---------- Claude spending across all accounts ----------

def _usage_path():
    return account_dir().parent / SHARED_USAGE


def _load_shared_usage() -> None:
    global _usage_loaded
    if _usage_loaded:
        return
    path = _usage_path()
    if not path.exists():
        try:
            cloud_store.download(SHARED_USAGE, path)
        except Exception as exc:
            print(f"accounts: couldn't load shared Claude usage: {exc}")
            return  # try again next time rather than starting from $0
    _usage_loaded = True


def shared_cost() -> float:
    with _usage_lock:
        _load_shared_usage()
        path = _usage_path()
        if not _usage_loaded:
            return float("inf")  # unknown: treat as over budget, to be safe
        return json.loads(path.read_text()).get("cost", 0.0) if path.exists() else 0.0


def add_shared_cost(cost: float) -> None:
    with _usage_lock:
        _load_shared_usage()
        path = _usage_path()
        total = json.loads(path.read_text()) if path.exists() else {"calls": 0, "cost": 0.0}
        total["calls"] += 1
        total["cost"] = round(total["cost"] + cost, 6)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(total))
    cloud_store.schedule_upload(SHARED_USAGE, path)
