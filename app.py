"""Vinyl Agent: value your collection, find deals, discover records.

Run with:  streamlit run app.py
Pages live in views/.
"""

import hmac
import sqlite3
import tempfile
from datetime import date

import streamlit as st

from core import storage
from core.config import db_path, get_app_passcode, is_friend_edition
from core.ui import demo_mode

st.set_page_config(page_title="Vinyl Agent", page_icon="💿", layout="wide")
st.logo("assets/logo.svg", size="large", icon_image="assets/icon.svg")

# ----- Passcode (only when APP_PASSCODE is set, e.g. a copy on the web for a friend) -----
passcode = get_app_passcode()
if passcode and not st.session_state.get("unlocked"):
    st.title("Vinyl Agent")
    with st.form("unlock"):
        entered = st.text_input("Passcode", type="password")
        if st.form_submit_button("Open", type="primary"):
            if hmac.compare_digest(entered.strip(), passcode):
                st.session_state["unlocked"] = True
                st.rerun()
            st.error("That passcode isn't right.")
    st.stop()

friend = is_friend_edition()
new_alerts = storage.count_new_alerts()
records = storage.list_records()

collection_pages = [st.Page("views/collection.py", title="My Collection", icon=":material/album:", default=True)]
if not demo_mode():
    collection_pages.append(st.Page("views/add.py", title="Add records", icon=":material/add_a_photo:",
                                    url_path="add"))
pages = {
    "My records": collection_pages,
    "Buying": [
        st.Page("views/wishlist.py", title="Wishlist & Deals", icon=":material/sell:"),
        st.Page("views/alerts.py", title=f"Alerts · {new_alerts} new" if new_alerts else "Alerts",
                icon=":material/notifications:", url_path="alerts"),
    ],
    "Listening": [
        st.Page("views/discover.py", title="Discover", icon=":material/explore:", url_path="discover"),
    ],
}

nav = st.navigation(pages)
with st.sidebar:
    valued = sum(1 for r in records if (r.get("value") or {}).get("status") == "ok")
    st.markdown(f"**{len(records)}** records  \n**{valued}** with a value  \n**{new_alerts}** new deals")
    if friend:
        st.caption("Values your record collection, finds fair prices on records you want, and suggests what "
                   "to listen to next. It never buys anything.")
        with st.popover("Backup", icon=":material/save:", width="stretch"):
            st.caption("This website can reset when it restarts. Download a backup now and then, especially "
                       "after adding records, and restore it here if your collection ever disappears.")
            st.download_button("Download backup", db_path().read_bytes(), icon=":material/download:",
                               file_name=f"vinyl-agent-backup-{date.today()}.db", width="stretch")
            up = st.file_uploader("Restore a backup", type=["db"])
            if up and st.button("Restore it (replaces what's here now)", width="stretch"):
                with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
                    tmp.write(up.getvalue())
                    tmp.flush()
                    try:
                        conn = sqlite3.connect(tmp.name)
                        conn.execute("SELECT count(*) FROM collection").fetchone()
                        conn.close()
                        ok = True
                    except sqlite3.DatabaseError:
                        ok = False
                if ok:
                    db_path().write_bytes(up.getvalue())
                    st.success("Restored.")
                    st.rerun()
                else:
                    st.error("That file isn't a Vinyl Agent backup.")
    else:
        st.caption("Most of these records were my grandfather’s. This app helps me figure out what I have, "
                   "find fair prices on records I want, and pick what to listen to next.")
        st.caption("[Code on GitHub](https://github.com/mcrask26/vinyl-agent)")
nav.run()
