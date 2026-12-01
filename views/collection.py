"""My Collection: add records, match each to its exact Discogs pressing, and track their value."""

from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

from core import collection, grading, storage, valuation
from core.config import MissingKeyError, get_discogs_token, show_collection_total
from core.format import ago, condition, money, money_range, pressing
from core.ui import demo_mode, flash, md, show_flash
from tools import discogs, ebay, spotify

ACCENT = "#B4441C"  # matches primaryColor in .streamlit/config.toml


# ---------- Small helpers ----------

def for_sale(market: dict, currency: str) -> str:
    """'3 · from $15.00' — what's listed on Discogs right now (any condition)."""
    if not market:
        return ""
    n = market.get("num_for_sale") or 0
    lowest = market.get("lowest_price")
    if not n:
        return "None listed"
    return (f"{n} for sale · cheapest {money(lowest, market.get('currency') or currency)} (any condition)"
            if lowest is not None else f"{n} for sale")


def discogs_ready():
    try:
        get_discogs_token()
        return True, None
    except MissingKeyError as exc:
        return False, str(exc)


@st.cache_data(ttl=3600, show_spinner=False)
def search_discogs(artist, album, catno):
    return discogs.find_release_candidates(artist, album, catno)


def title_of(rec: dict) -> str:
    rel = rec.get("release") or {}
    year = rel.get("year")
    return f"{rec['artist']} – {rec['album']}" + (f" ({year})" if year else "")


def spotify_url(rec: dict) -> str:
    """The album on Spotify if we found it, otherwise a Spotify search for it."""
    return (rec.get("release") or {}).get("spotify") or spotify.search_link(rec["artist"], rec["album"])


def short_pressing(rel: dict) -> str:
    """'Reprise Records RS-6267 · US': label, first catalog number and country."""
    label = (rel.get("labels") or [""])[0]
    catno = (rel.get("catno") or "").split(",")[0].strip()
    return " · ".join(x for x in [" ".join(y for y in [label, catno] if y), rel.get("country")] if x)


def value_note(rec: dict) -> str:
    if not rec["release_id"]:
        return "Not matched to Discogs yet, so no value."
    value = rec.get("value")
    if not value:
        return "Value not fetched yet. Click “Refresh values”."
    if value.get("locked"):
        return "Unknown: Discogs price data is off for your account, and eBay keys aren't set."
    return value.get("reason", "") if value.get("status") != valuation.OK else ""


# ---------- Page ----------

st.title("My Collection")
st.caption("Every record is matched to its exact pressing on Discogs, then valued from what comparable "
           "copies are listed for on eBay right now.")

ready, key_problem = discogs_ready()
demo = demo_mode()
if not ready and not demo:
    st.warning(key_problem, icon=":material/key:")

show_flash()
records = storage.list_records()
summary = valuation.summarize(records)
cur = summary["currency"] or "USD"
prices_locked = any((r.get("value") or {}).get("locked") for r in records)
ebay_valued = any((r.get("value") or {}).get("source") == "ebay" for r in records)
if prices_locked and not ebay_valued:
    st.info("**Values are Unknown for now.** Discogs only shares sale-based prices with accounts that "
            "finished seller setup, including connecting PayPal "
            f"([seller settings]({discogs.SELLER_SETTINGS_URL})). Without that, the app can estimate values "
            "from eBay listings once eBay keys are set (see README.md), then click “Refresh values”.\n\n"
            "Until then, the table only shows the **cheapest copy listed for sale, in any condition**. "
            "That's usually a worn or damaged copy, so it is **not** what your record is worth: "
            "a 25¢ listing doesn't mean a nice copy sells for 25¢.", icon=":material/lock:")

# ----- Summary + refresh -----

last_valued = max((r["valued_at"] for r in records if r["valued_at"]), default=None)
show_total = show_collection_total()
if show_total:
    c1, c2, c3, c4 = st.columns([1.3, 1, 1, 1])
    c1.metric("Total collection value", money(summary["total_typical"], cur) if summary["valued"] else "Unknown",
              help="Sum of the typical value of every valued record. Records without a value aren't counted.")
    c1.caption(md(f"Range {money_range(summary['total_low'], summary['total_high'], cur)}") if summary["valued"] else
               "No valued records yet.")
else:  # each record keeps its own value; the collection's total isn't shown (SHOW_COLLECTION_TOTAL=1 to show it)
    c2, c3, c4 = st.columns([1, 1, 1])
c2.metric("Records", summary["count"])
c3.metric("With a value", summary["valued"])
c3.caption(f"{summary['unvalued']} unknown" + (f" · {summary['low_confidence']} low confidence"
                                                  if summary.get("low_confidence") else ""))
refresh = False
if demo:
    c4.metric("Values last updated", ago(last_valued))
else:
    with c4:
        st.caption(f"Values last updated {ago(last_valued)}")
        refresh = st.button("Refresh values", icon=":material/refresh:", type="primary",
                            disabled=not ready or not records,
                            help="Re-prices every matched record and saves a snapshot for the chart. About 3 to 5 "
                                 "seconds per record.")
if summary["mixed_currency"]:
    st.warning("Your records are priced in more than one currency, so the total mixes currencies. "
               "Set DISCOGS_CURRENCY and your Discogs seller currency to match.")

if refresh:
    bar = st.progress(0.0, text="Starting…")

    def on_progress(i, n, rec):
        bar.progress((i - 1) / max(n, 1), text=f"Pricing {i} of {n}: {rec['artist']} – {rec['album']}")

    try:
        result = collection.refresh_all(on_progress)
    except (discogs.DiscogsError, ebay.EbayError) as exc:
        bar.empty()
        st.error(f"Refresh stopped: {exc}", icon=":material/error:")
    else:
        bar.empty()
        msg = f"Refreshed {result['refreshed']} record(s)."
        if result["unmatched"]:
            msg += f" {result['unmatched']} unmatched record(s) skipped."
        if result["snapshot_saved"]:
            msg += " Value snapshot saved."
        else:
            msg += " No value snapshot saved, since no record has a value yet."
        flash("success", msg)
        for rec, why in result["failures"]:
            flash("warning", f"{rec['artist']} – {rec['album']}: {why} (its previous value was kept)")
        st.rerun()

# ----- Most valuable + chart -----

top = valuation.most_valuable(records)
if show_total:
    left, right = st.columns([1.3, 1], gap="large")
else:
    left, right = st.container(), None
with left:
    if not records and not demo:
        with st.container(border=True):
            st.markdown("**Start here:** take photos or a short video of your records and upload them. "
                        "The agent reads which records they are and values each one.")
            st.page_link("views/add.py", label="Add records from photos or video", icon=":material/add_a_photo:")
    elif not top:
        st.subheader("Most valuable")
        st.info("Add and match records to see your most valuable ones here.")
    else:
        st.subheader("Most valuable")
        cols = st.columns(5)
        for col, rec in zip(cols, top):
            rel = rec["release"] or {}
            with col:
                if rel.get("thumb"):
                    st.image(rel.get("cover") or rel["thumb"], width="stretch")
                st.markdown(md(f"**{money(rec['value']['typical'], rec['value']['currency'])}**"))
                grade = grading.short(rec["media_condition"])
                st.caption(f"{rec['artist']} – {rec['album']}" + (f" · {grade}" if grade else ""))

if right is not None:
    with right:
        st.subheader("Value over time")
        snaps = storage.list_snapshots()
        if not snaps:
            st.info("The chart starts once your records have values." if prices_locked else
                    "Each “Refresh values” saves a snapshot. Refresh to start the chart.")
        else:
            df = pd.DataFrame(snaps)
            df["when"] = pd.to_datetime(df["taken_at"]).dt.tz_convert(None)
            df["range"] = [money_range(lo, hi, c) for lo, hi, c in zip(df.total_low, df.total_high, df.currency)]
            df["typical"] = [money(v, c) for v, c in zip(df.total_typical, df.currency)]
            base = alt.Chart(df).encode(x=alt.X("when:T", title=None))
            tooltip = [alt.Tooltip("when:T", title="Date", format="%b %d, %Y %H:%M"),
                       alt.Tooltip("typical:N", title="Typical"), alt.Tooltip("range:N", title="Range"),
                       alt.Tooltip("valued_count:Q", title="Records valued")]
            band = base.mark_area(opacity=0.15, color=ACCENT).encode(
                y=alt.Y("total_low:Q", title=f"Collection value ({cur})", scale=alt.Scale(zero=False)),
                y2="total_high:Q")
            line = base.mark_line(color=ACCENT, strokeWidth=2).encode(y="total_typical:Q")
            points = base.mark_point(color=ACCENT, filled=True, size=70).encode(y="total_typical:Q", tooltip=tooltip)
            st.altair_chart((band + line + points).properties(height=230), use_container_width=True)
            st.caption("Line: typical value. Shaded band: low to high range."
                       + (" Refresh again on another day to see a trend." if len(snaps) == 1 else ""))

st.divider()

# ----- Add a record + match it -----

matching = st.session_state.get("matching")


def start_matching(record_id, artist, album, catno, media, sleeve, notes):
    try:
        candidates, note = search_discogs(artist, album, catno)
    except (discogs.DiscogsError, MissingKeyError) as exc:
        st.error(f"Couldn't search Discogs: {exc}", icon=":material/error:")
        return
    st.session_state["matching"] = dict(record_id=record_id, artist=artist, album=album, catno=catno,
                                        media=media, sleeve=sleeve, notes=notes,
                                        candidates=candidates, note=note)
    st.rerun()


def confirm(release_id: int):
    m = st.session_state["matching"]
    record_id = m["record_id"]
    is_new = record_id is None
    if is_new:
        record_id = storage.add_record(m["artist"], m["album"], m["catno"], m["media"], m["sleeve"], m["notes"])
    try:
        rec = collection.confirm_match(record_id, release_id)
    except (discogs.DiscogsError, MissingKeyError) as exc:
        rec = storage.get_record(record_id)
        if rec and rec["release_id"] == release_id:
            flash("warning", f"Matched “{title_of(rec)}”, but its value couldn't be fetched: {exc}")
        else:
            if is_new:
                storage.delete_record(record_id)
            st.error(f"Couldn't load that release from Discogs: {exc}", icon=":material/error:")
            return
    else:
        v = rec["value"]
        if v.get("locked"):
            flash("info", f"Added “{title_of(rec)}”. Its value is unknown until Discogs price data is turned on.")
        elif v["status"] == valuation.OK:
            flash("success", f"Added “{title_of(rec)}”: typically {money(v['typical'], v['currency'])} "
                             f"({money_range(v['low'], v['high'], v['currency'])}).")
        else:
            flash("info", f"Added “{title_of(rec)}”. {v['reason']}")
    st.session_state.pop("matching", None)
    st.rerun()


if not matching and not demo:
    with st.expander("Add a record", icon=":material/add:", expanded=not records):
        with st.form("add_record", clear_on_submit=False, border=False):
            a1, a2, a3 = st.columns(3)
            artist = a1.text_input("Artist *", placeholder="Led Zeppelin")
            album = a2.text_input("Album *", placeholder="Led Zeppelin IV")
            catno = a3.text_input("Catalog number (optional)", placeholder="SD 7208",
                                  help="Printed on the spine, back cover or label. It's the best way to find "
                                       "your exact pressing.")
            b1, b2, b3 = st.columns(3)
            media = b1.selectbox("Record condition *", grading.MEDIA_GRADES, index=None,
                                 placeholder="Choose a grade", help=grading.GRADE_HELP)
            sleeve = b2.selectbox("Sleeve condition", grading.SLEEVE_GRADES, index=None, placeholder="Choose a grade")
            notes = b3.text_input("Notes", placeholder="e.g. small seam split")
            submitted = st.form_submit_button("Find on Discogs", icon=":material/search:", disabled=not ready)
        if submitted:
            missing = [n for n, v in [("artist", artist.strip()), ("album", album.strip()), ("record condition", media)] if not v]
            if missing:
                st.error(f"Please fill in: {', '.join(missing)}.")
            else:
                start_matching(None, artist.strip(), album.strip(), catno.strip(), media, sleeve, notes)
elif matching:
    with st.container(border=True):
        verb = "Re-match" if matching["record_id"] else "Match"
        st.subheader(f"{verb}: {matching['artist']} – {matching['album']}")
        st.caption("Pick the pressing that matches yours. Check the label, catalog number and country "
                   "against your record. Pressings with a matching catalog number come first, then the most common.")
        if matching["note"]:
            st.info(matching["note"])
        cands = matching["candidates"]
        if not cands:
            st.warning("Discogs has no vinyl release matching this artist and album. Check the spelling, try fewer "
                       "words, or paste the Discogs link below.")
        for row_start in range(0, len(cands), 3):
            cols = st.columns(3)
            for col, c in zip(cols, cands[row_start:row_start + 3]):
                with col.container(border=True):
                    img, info = st.columns([1, 2])
                    if c["thumb"]:
                        img.image(c["thumb"], width="stretch")
                    info.markdown(f"**{c['artist']} – {c['album']}**")
                    info.caption(" · ".join(str(x) for x in [c["year"] or "year unknown", c["country"]] if x))
                    info.caption(" · ".join(x for x in [", ".join(c["labels"][:2]), c["catno"]] if x))
                    info.caption(", ".join(f for f in c["formats"] if f != "Vinyl"))
                    tag = "✅ Catalog number matches · " if c["catno_match"] else ""
                    info.caption(f"{tag}{c['have']:,} people own this · [view on Discogs]({c['url']})")
                    if st.button("This is my pressing", key=f"pick_{c['release_id']}", width="stretch"):
                        confirm(c["release_id"])

        st.markdown("**Not listed?** Find your pressing on discogs.com and paste its link:")
        p1, p2 = st.columns([3, 1], vertical_alignment="bottom")
        pasted = p1.text_input("Discogs release link or ID", placeholder="https://www.discogs.com/release/1234567",
                               label_visibility="collapsed")
        if p2.button("Use this link", width="stretch"):
            try:
                confirm(discogs.parse_release_ref(pasted))
            except ValueError as exc:
                st.error(str(exc))

        b1, b2, _ = st.columns([1, 1, 2])
        if matching["record_id"] is None and b1.button("Save without a match", help="It's kept in your collection "
                                                       "with no value. You can match it later."):
            storage.add_record(matching["artist"], matching["album"], matching["catno"], matching["media"],
                               matching["sleeve"], matching["notes"])
            flash("info", f"Saved “{matching['artist']} – {matching['album']}” without a Discogs match, so it has no value yet.")
            st.session_state.pop("matching")
            st.rerun()
        if b2.button("Cancel"):
            st.session_state.pop("matching")
            st.rerun()

# ----- The collection table -----

st.subheader(f"All records ({len(records)})")
if not records:
    st.caption("No records yet.")
    st.stop()

query = st.text_input("Filter", placeholder="Search by artist, album or label…", label_visibility="collapsed")
any_graded = any(r["media_condition"] for r in records)
rows = []
for rec in records:
    rel = rec.get("release") or {}
    v = rec.get("value") or {}
    ok = v.get("status") == valuation.OK
    row = {
        "id": rec["id"],
        "Cover": rel.get("thumb") or None,
        "Artist": rec["artist"],
        "Album": rec["album"],
        "Year": rel.get("year"),
        "Value": v.get("typical") if ok else None,
        "Range": money_range(v["low"], v["high"], v["currency"]) if ok else "Unknown",
        "Confidence": (v.get("confidence") or "").capitalize() if ok else "",
        "Songs": len(rel.get("tracklist") or []) or None,
        "Pressing": short_pressing(rel) if rec["release_id"] else "Not matched",
        "Discogs": rel.get("url"),
        "Spotify": spotify_url(rec),
    }
    if any_graded:
        row["Condition"] = condition(rec["media_condition"], rec["sleeve_condition"])
    rows.append(row)
df = pd.DataFrame(rows)
if query:
    q = query.lower()
    df = df[df[["Artist", "Album", "Pressing"]].apply(lambda r: q in " ".join(r.astype(str)).lower(), axis=1)]

money_fmt = "$%.2f" if cur == "USD" else "%.2f " + cur
st.dataframe(
    df.drop(columns=["id"]), hide_index=True, row_height=60, width="stretch",
    column_config={
        "Cover": st.column_config.ImageColumn(width="small"),
        "Year": st.column_config.NumberColumn(format="%d", width="small"),
        "Value": st.column_config.NumberColumn(format=money_fmt, width="small",
                                               help="Typical value: the middle price of comparable eBay listings."),
        "Range": st.column_config.TextColumn(help="The middle half of comparable listings' prices."),
        "Confidence": st.column_config.TextColumn(
            width="small",
            help="How far to trust the value. Good: 10 or more comparable listings of this pressing. "
                 "Medium: 5 to 9, or other pressings mixed in. Low: fewer than 5, so treat it as a rough guide."),
        "Songs": st.column_config.NumberColumn(width="small", help="Number of songs. See them under Record details."),
        "Pressing": st.column_config.TextColumn(help="Label, catalog number and country of this exact pressing."),
        "Condition": st.column_config.TextColumn(help="Record / sleeve grade"),
        "Discogs": st.column_config.LinkColumn(display_text="Open", width="small"),
        "Spotify": st.column_config.LinkColumn(display_text="Listen", width="small",
                                               help="Opens the album on Spotify (a Spotify search if it isn't there)."),
    },
)

# ----- One record -----

st.subheader("Record details")
st.caption("Pick a record to see its pressing, how its value was worked out, and its songs.")
by_id = {r["id"]: r for r in records}
chosen = st.selectbox("Record", list(by_id), format_func=lambda i: title_of(by_id[i]), label_visibility="collapsed")
rec = by_id[chosen]
rel = rec.get("release") or {}
v = rec.get("value") or {}

with st.container(border=True):
    pic, details = st.columns([1, 3], gap="large")
    if rel.get("cover"):
        pic.image(rel["cover"], width="stretch")
    with details:
        st.markdown(f"### {title_of(rec)}")
        if rec["release_id"]:
            st.caption(pressing(rel))
            if rel.get("genres") or rel.get("styles"):
                st.caption(" · ".join(rel.get("genres", []) + rel.get("styles", [])))
            if v.get("status") == valuation.OK:
                level = (v.get("confidence") or "").capitalize()
                st.markdown(md(f"Value **{money(v['typical'], v['currency'])}** · range "
                               f"{money_range(v['low'], v['high'], v['currency'])}"
                               + (f" · {level} confidence" if level else "")))
                st.caption(v["reason"])
            else:
                st.warning(value_note(rec))

            songs = rel.get("tracklist") or []
            buttons = st.container(horizontal=True, gap="small")
            if songs:
                with buttons.popover(f"Songs ({len(songs)})", icon=":material/queue_music:", width="content"):
                    st.markdown(f"**{title_of(rec)}**")
                    for t in songs:
                        line = f"{t['position']}  {t['title']}" if t.get("position") else t["title"]
                        st.markdown(md(line + (f"  ·  {t['duration']}" if t.get("duration") else "")))
            if v.get("source") == "ebay" and v.get("listings"):
                with buttons.popover(f"eBay listings ({len(v['listings'])})", icon=":material/sell:", width="content"):
                    st.caption("Fixed-price listings found for this record, with the grade read from each. "
                               "Auctions, bootlegs and listings that describe damage are left out.")
                    for l in sorted(v["listings"], key=lambda l: l["price"])[:25]:
                        st.caption(md(f"{money(l['price'])} · {grading.short(l['grade']) if l['grade'] else 'grade unknown'}"
                                      f" · [{l['title']}]({l['url']})"))
            if rel.get("url"):
                buttons.link_button("Discogs", rel["url"], icon=":material/open_in_new:", width="content")
            buttons.link_button("Spotify" if rel.get("spotify") else "Find on Spotify", spotify_url(rec),
                           icon=":material/headphones:", width="content")
            if rec.get("suggestions"):
                with st.popover("Price by condition"):
                    st.table(pd.DataFrame(
                        [{"Grade": g, "Suggested": money(rec["suggestions"][g], v.get("currency") or cur)}
                         for g in grading.MEDIA_GRADES if g in rec["suggestions"]]).set_index("Grade"))
            st.caption(f"Valued {ago(rec['valued_at'])}"
                       + (f" · {rec['notes']}" if rec.get("notes") else ""))
        else:
            st.warning("Not matched to a Discogs release, so it has no value. Use “Match on Discogs”.")
        if rec["catno_entered"]:
            st.caption(f"Catalog number you entered: {rec['catno_entered']}")

    with st.expander("Edit this record", icon=":material/edit:"):
        with st.form(f"edit_{chosen}", border=False):
            media_i = grading.MEDIA_GRADES.index(rec["media_condition"]) if rec["media_condition"] in grading.MEDIA_GRADES else None
            sleeve_i = grading.SLEEVE_GRADES.index(rec["sleeve_condition"]) if rec["sleeve_condition"] in grading.SLEEVE_GRADES else None
            f1, f2, f3 = st.columns(3)
            new_media = f1.selectbox("Record condition", grading.MEDIA_GRADES, index=media_i, help=grading.GRADE_HELP)
            new_sleeve = f2.selectbox("Sleeve condition", grading.SLEEVE_GRADES, index=sleeve_i)
            new_notes = f3.text_input("Notes", value=rec["notes"] or "")
            if st.form_submit_button("Save changes"):
                collection.change_condition(chosen, new_media, new_sleeve, new_notes)
                flash("success", "Saved. The value was re-estimated from the saved listings.")
                st.rerun()

        e1, e2, e3, _ = st.columns([1, 1, 1, 2])
        if not demo:
            if e1.button("Refresh value", disabled=not ready or not rec["release_id"], width="stretch"):
                try:
                    collection.revalue_record(chosen)
                    flash("success", "Value refreshed.")
                    st.rerun()
                except (discogs.DiscogsError, MissingKeyError, ValueError) as exc:
                    st.error(f"Couldn't refresh: {exc}")
            if e2.button("Re-match" if rec["release_id"] else "Match on Discogs", disabled=not ready, width="stretch"):
                start_matching(chosen, rec["artist"], rec["album"], rec["catno_entered"] or "",
                               rec["media_condition"], rec["sleeve_condition"], rec["notes"])
        with e3.popover("Delete", width="stretch"):
            st.write("Remove this record from your collection?")
            if st.button("Yes, delete", type="primary", key=f"del_{chosen}"):
                storage.delete_record(chosen)
                flash("info", f"Deleted “{title_of(rec)}”.")
                st.rerun()
