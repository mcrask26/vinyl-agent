"""Vinyl Agent: value your collection, find deals, discover records.

Run with:  streamlit run app.py
Pages live in views/.
"""

import streamlit as st

from core import storage

st.set_page_config(page_title="Vinyl Agent", page_icon="💿", layout="wide")
st.logo("assets/logo.svg", size="large", icon_image="assets/icon.svg")

new_alerts = storage.count_new_alerts()
records = storage.list_records()

pages = {
    "My records": [
        st.Page("views/collection.py", title="My Collection", icon=":material/album:", default=True),
    ],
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
    st.caption("Most of these records were my grandfather’s. This app helps me figure out what I have, "
               "find fair prices on records I want, and pick what to listen to next.")
    st.caption("[Code on GitHub](https://github.com/mcrask26/vinyl-agent)")
nav.run()
