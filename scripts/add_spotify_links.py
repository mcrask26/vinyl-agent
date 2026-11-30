"""Save a Spotify album link with each record (uses your saved Spotify login from the Discover page).

Run from the project folder:  .venv/bin/python -m scripts.add_spotify_links
Records Spotify doesn't have get a Spotify search link instead.
"""

import time

from core import storage
from tools import spotify


def main() -> None:
    token = storage.get_state("spotify_token")
    if not token:
        raise SystemExit("Log in with Spotify on the Discover page first.")
    found = missing = 0
    for rec in storage.list_records():
        rel = rec.get("release") or {}
        if rel.get("spotify_checked"):
            continue
        if time.time() > token.get("expires_at", 0):
            token = spotify.refresh(token)
            storage.set_state("spotify_token", token)
        artist = rel.get("artist") or rec["artist"]
        url = spotify.find_album(token, artist, rec["album"]) or (
            spotify.find_album(token, rec["artist"], rec["album"]) if artist != rec["artist"] else "")
        rel.update(spotify=url, spotify_checked=True)
        storage.update_record(rec["id"], release=rel)
        found, missing = (found + 1, missing) if url else (found, missing + 1)
        print(("found  " if url else "search ") + f"{rec['artist']} – {rec['album']}")
        time.sleep(0.2)
    print(f"\nAlbum links: {found} · search links: {missing}")


if __name__ == "__main__":
    main()
