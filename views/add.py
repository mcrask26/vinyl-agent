"""Add records: upload photos or videos of a shelf, Claude reads which records they are, you check the
list, then each one is matched to its pressing on Discogs and valued."""

import pandas as pd
import streamlit as st

from core import importer, shelf, storage
from core.ui import claude_status, demo_mode, flash, md, show_flash
from tools import claude

COST_PER_IMAGE = 0.0045  # measured: 37 video frames cost about $0.16 on Claude Sonnet 5.5


def progress_bar(label):
    bar = st.progress(0.0, text=label)
    return bar, lambda frac, text: bar.progress(min(max(frac, 0.0), 1.0), text=text)


st.title("Add records")
st.caption("Upload photos or a short video of your records. Claude reads which records they are, you check "
           "the list, and then the agent finds each one on Discogs and values it.")
show_flash()

if demo_mode():
    st.caption("Adding records needs the app's Discogs key, which this copy doesn't have.")
    st.stop()
if not claude.enabled():
    st.warning("Reading photos needs Claude. Add ANTHROPIC_API_KEY to this copy's settings.", icon=":material/key:")
    st.stop()
claude_status()

with st.expander("Tips for photos and videos that read well", icon=":material/lightbulb:"):
    st.markdown(
        "- **Covers are easiest.** Lay records out a few at a time, or flip through and take a photo of each front.\n"
        "- **Spines work too** if the writing is readable: good light, phone held close, no glare.\n"
        "- **Videos:** pan slowly along the shelf, about a hand's width per second. Record in 1080p, "
        "not 4K, and keep each video under 2 minutes.\n"
        "- Anything Claude can't read clearly is left out rather than guessed, so you can add it by hand afterwards.")

files = st.file_uploader("Photos or videos", type=shelf.PHOTO_TYPES + shelf.VIDEO_TYPES, accept_multiple_files=True)
if files:
    n_photos = sum(1 for f in files if f.name.rsplit(".", 1)[-1].lower() in shelf.PHOTO_TYPES)
    n_videos = len(files) - n_photos
    estimate = (n_photos + n_videos * shelf.MAX_FRAMES / 2) * COST_PER_IMAGE
    st.caption(md(f"{n_photos} photo(s), {n_videos} video(s) · about ${max(estimate, 0.01):.2f} of Claude to read"))
    if st.button("Read my records", type="primary", icon=":material/document_scanner:"):
        bar, prog = progress_bar("Getting the photos ready…")
        images, bad = [], []
        for i, f in enumerate(files, start=1):
            prog(i / len(files) * 0.2, f"Getting {f.name} ready…")
            ext = f.name.rsplit(".", 1)[-1].lower()
            try:
                if ext in shelf.VIDEO_TYPES:
                    images += shelf.video_frames(f.getvalue(), suffix="." + ext)
                else:
                    images.append(shelf.photo_to_jpeg(f.getvalue()))
            except Exception as exc:  # an unreadable or unsupported file shouldn't stop the rest
                bad.append(f"{f.name} ({exc.__class__.__name__})")
        result, problems = claude.read_shelf(images, on_progress=lambda frac, text: prog(0.2 + frac * 0.8, text))
        bar.empty()
        found = shelf.merge(result["records"], storage.list_records())
        storage.set_state("shelf_found", {"rows": found, "unreadable": result["unreadable"], "images": len(images)})
        for b in bad:
            flash("warning", f"Couldn't open {b}.")
        for p in dict.fromkeys(problems):
            flash("warning", f"Claude: {p}")
        st.rerun()

saved = storage.get_state("shelf_found")
if saved and saved.get("rows") is not None:
    rows = saved["rows"]
    st.subheader("Check the list")
    new = [r for r in rows if not r["owned"]]
    st.caption(f"Claude read {len(rows)} record(s) in {saved['images']} image(s)"
               + (f", {len(rows) - len(new)} already in your collection" if len(new) < len(rows) else "")
               + (f". {saved['unreadable']} more were visible but not readable." if saved["unreadable"] else ".")
               + " Fix any names, untick anything wrong, and add rows for anything missed.")
    df = pd.DataFrame([{"Add": not r["owned"], "Artist": r["artist"], "Album": r["album"],
                        "Catalog no.": r["catno"], "How sure": r["confidence"].capitalize(),
                        "Already have it": r["owned"]} for r in rows],
                      columns=["Add", "Artist", "Album", "Catalog no.", "How sure", "Already have it"])
    edited = st.data_editor(
        df, hide_index=True, num_rows="dynamic", width="stretch", key="shelf_editor",
        column_config={
            "Add": st.column_config.CheckboxColumn(width="small"),
            "How sure": st.column_config.TextColumn(disabled=True, width="small",
                                                    help="How clearly Claude could read it. Check the Low ones."),
            "Already have it": st.column_config.CheckboxColumn(disabled=True, width="small"),
        })
    picked = [{"artist": str(r["Artist"] or ""), "album": str(r["Album"] or ""), "catno": str(r["Catalog no."] or "")}
              for _, r in edited.iterrows() if r["Add"] is not False and str(r["Artist"] or "").strip()
              and str(r["Album"] or "").strip()]
    c1, c2 = st.columns([1, 1])
    if c1.button(f"Add {len(picked)} record(s) to my collection", type="primary", disabled=not picked,
                 icon=":material/library_add:", width="stretch"):
        bar, prog = progress_bar("Finding pressings on Discogs and valuing them…")
        st.caption(f"This takes about 5 seconds per record ({max(1, len(picked) * 5 // 60)} min or so). "
                   "If it gets interrupted, press the button again: records already added are skipped.")
        out = importer.import_rows(picked, log=lambda m: None, on_progress=prog)
        bar.empty()
        storage.delete_state("shelf_found")
        msg = f"Added {out['added']} record(s) to My Collection."
        if out["skipped"]:
            msg += f" {out['skipped']} were already there."
        if out["unmatched"]:
            msg += " Not found on Discogs (use Re-match on My Collection): " + "; ".join(out["unmatched"]) + "."
        flash("success", msg + " Open My Collection to see them, and check the pressings marked “please check”.")
        for f in out["failed"]:
            flash("warning", f)
        st.rerun()
    if c2.button("Start over", width="stretch"):
        storage.delete_state("shelf_found")
        st.rerun()
