"""Small Streamlit helpers shared by the pages."""

import streamlit as st


def md(text: str) -> str:
    """Escape $ so Streamlit's markdown doesn't treat "$18 – $45" as a math formula."""
    return (text or "").replace("$", "\\$")


def flash(kind: str, text: str) -> None:
    """Show a message after the next rerun (st.rerun clears anything shown before it)."""
    st.session_state.setdefault("flash", []).append((kind, md(text)))


def show_flash() -> None:
    for kind, text in st.session_state.pop("flash", []):
        getattr(st, kind)(text)


def claude_status() -> None:
    """One line saying whether Claude is helping on this page and what it has cost so far."""
    from tools import claude

    if not claude.enabled():
        st.caption(":material/smart_toy: Claude is off, so the app uses its built-in rules (free). "
                   "Add ANTHROPIC_API_KEY to .env to turn it on.")
        return
    used = claude.usage()
    spent = "nothing spent yet" if not used["calls"] else \
        f"{used['calls']} request{'s' if used['calls'] != 1 else ''}, about ${used['cost']:.2f} spent so far" \
        if used["cost"] >= 0.005 else f"{used['calls']} request{'s' if used['calls'] != 1 else ''}, under 1 cent spent so far"
    st.caption(md(f":material/smart_toy: Claude is on · {spent}"))


def demo_mode() -> bool:
    """True on a copy of the app with no Discogs key, such as the public website.

    The app is built around one person's collection, so a visitor isn't asked to set up keys:
    they see a read-only showcase of the results already saved.
    """
    from core.config import MissingKeyError, get_discogs_token

    try:
        get_discogs_token()
        return False
    except MissingKeyError:
        return True


def demo_banner() -> None:
    if demo_mode():
        st.info("**This is a read-only demo of my Vinyl Agent.** It’s built around my own record collection, "
                "so it shows what the agent has already found for me. Searching for new data runs on my own "
                "computer, where my accounts are connected.", icon=":material/album:")
