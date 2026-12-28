"""The position anomalies page: why was this flagged, and what else could explain it?"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from ais_integrity.app import map as maps
from ais_integrity.app.colors import ACCENT, FLAG, INK, PAGE, SHIP
from ais_integrity.app.data import MINUTES_AROUND, ScreenDay
from ais_integrity.app.shared import cleaning_details, day_caption, picker, street_map_toggle
from ais_integrity.export import FORMATS
from ais_integrity.rules.impossible_speed import (POSSIBLE_CAUSES, RULE_ID, RULE_VERSION,
                                                 round_speed)


def _key(meaning: str, color: str, width: int, ring: str = "") -> str:
    """One entry of the map key: a line, with a ring at each end if `ring` gives its fill."""
    end = (f'<span style="width:12px;height:12px;border-radius:50%;border:2px solid {color};'
           f'background:{ring}"></span>') if ring else ""
    line = f'<span style="width:22px;height:{width}px;background:{color}"></span>'
    return ('<span style="display:inline-flex;align-items:center;margin-right:24px">'
            f'{end}{line}{end}<span style="margin-left:8px">{meaning}</span></span>')


# The same marks and colors as in map.py.
MAP_KEY = '<div style="display:flex;flex-wrap:wrap;row-gap:8px">' + "".join([
    _key("Flagged pair", FLAG, 2, ring=PAGE),
    _key("Chosen event", FLAG, 4, ring=FLAG),
    _key("Chosen ship", ACCENT, 4),
    _key("All tracks", SHIP, 2),
]) + "</div>"


def _event_name(event: pd.DataFrame) -> str:
    first = event.iloc[0]
    count = len(event)
    return (f"Event {first.event} · {first.vessel_ref} · {first.time_start:%H:%M} UTC · "
            f"{count} flag{'s' if count > 1 else ''}")


def speed_chart(flag, speed_limit: float) -> alt.LayerChart:
    """The speeds the ship reported beside the speed it needed, with the limit as a line."""
    rows = pd.DataFrame({
        "what": ["Reported before", "Reported after", "Needed"],
        "knots": [flag.reported_speed_start_kn, flag.reported_speed_end_kn, flag.speed_kn],
        "color": [SHIP, SHIP, FLAG],
    })
    # A missing speed must read as missing, not as zero.
    rows["label"] = [f"{round_speed(k, speed_limit):g} knots" if pd.notna(k) else "Not given"
                     for k in rows["knots"]]
    longest = max(float(flag.speed_kn), speed_limit) * 1.4  # leaves room for the labels
    base = alt.Chart(rows).encode(y=alt.Y("what:N", sort=None, title=None,
                                          axis=alt.Axis(labelFontSize=14, labelLimit=160,
                                                        ticks=False, domain=False)))
    bars = base.mark_bar(size=18, cornerRadiusEnd=4).encode(
        x=alt.X("knots:Q", title=None, axis=None, scale=alt.Scale(domain=[0, longest])),
        color=alt.Color("color:N", scale=None), tooltip=["what:N", "label:N"])
    # Labels start to the right of both the bar and the limit line, so neither runs through them.
    rows["at"] = rows["knots"].fillna(0).clip(lower=speed_limit)
    labels = base.mark_text(
        align="left", dx=6, fontSize=14, color=INK).encode(x="at:Q", text="label:N")
    limit = alt.Chart(pd.DataFrame({"knots": [speed_limit]})).mark_rule(
        color=INK, strokeWidth=2).encode(x="knots:Q")
    return (bars + limit + labels).properties(height=120)


def _evidence_table(event: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "From (UTC)": event["time_start"].dt.strftime("%H:%M:%S"),
        "To (UTC)": event["time_end"].dt.strftime("%H:%M:%S"),
        "Gap (s)": event["gap_s"].astype(int),
        "Distance (nm)": event["distance_nm"].round(2),
        "Speed needed (kn)": [round_speed(speed, limit) for speed, limit in
                              zip(event["speed_kn"], event["speed_limit_kn"])],
        "Reported before (kn)": event["reported_speed_start_kn"],
        "Reported after (kn)": event["reported_speed_end_kn"],
        "First file row": event["source_row_start"],
        "Second file row": event["source_row_end"],
    })


def _downloads(day: ScreenDay) -> None:
    with st.container(border=True):
        st.subheader("Export all alerts")
        st.write("Keep these files private. Ship IDs are masked, but exact times and positions can "
                 "be matched to NOAA's public file.")
        uses = {"jsonl": ("JSON Lines", "for security tools"), "csv": ("CSV", "for spreadsheets"),
                "geojson": ("GeoJSON", "for maps")}
        for column, (ending, convert) in zip(st.columns(3), FORMATS.items()):
            name, use = uses[ending]
            column.download_button(f"{name}, {use}", convert(day.alerts), width="stretch",
                                   file_name=f"alerts.{ending}", on_click="ignore")


def page(day: ScreenDay) -> None:
    limit, gap = day.settings.speed_limit_knots, day.settings.longest_gap_minutes
    st.title("Position anomalies")
    day_caption(day)

    for column, name, value in zip(
            st.columns(4), ("Events to review", "Flags", "Ships with a flag", "Pairs judged"),
            (day.rule.events, day.rule.flags, day.rule.ships_flagged, day.rule.judged)):
        column.metric(name, f"{value:,}", border=True)
    st.write(f"A flag means two neighbouring reports from one ship need more than {limit:g} knots. "
             "Flags in a row count as one event. "
             f"{day.rule.over_longest_gap:,} pairs were more than {gap:g} minutes apart, so they "
             "were not judged.")
    if day.flags.empty:
        st.info(f"No pair of reports needed more than {limit:g} knots. The rule found nothing. "
                "That does not mean that every report is right.")
        cleaning_details(day)
        return

    names = {number: _event_name(event) for number, event in day.flags.groupby("event")}
    chosen = picker("Event to review", names, key="event")
    event = day.flags[day.flags["event"] == chosen]
    largest = event.loc[event["speed_kn"].idxmax()]
    near = day.pieces_near(largest.vessel_ref, event["time_start"].min(), event["time_end"].max())

    left, right = st.columns([3, 2], gap="medium")
    with left.container(border=True):
        zoom_column, street_column = st.columns(2)
        zoom = zoom_column.toggle("Zoom to this event", value=True, key="zoom")
        street_map = street_map_toggle(street_column)
        view = maps.view_of_area(day.settings.area)
        if zoom:
            view = maps.view_of([*event["latitude_start"], *event["latitude_end"]],
                                [*event["longitude_start"], *event["longitude_end"]])
        layers = [*maps.ship_layers(day.pieces, near), maps.place_layer(),
                  *maps.flag_layers(event if zoom else day.flags, chosen)]
        st.pydeck_chart(maps.make_deck(layers, view, street_map), height=maps.MAP_HEIGHT)
        st.html(MAP_KEY)
        st.caption(f"The chosen ship is shown {MINUTES_AROUND} minutes either way. Turn the zoom "
                   "off to see the other flagged pairs.")
    with right.container(border=True):
        st.subheader(f"Why event {chosen} was flagged")
        st.write(largest.why.split(" Possible causes:")[0])
        if len(event) > 1:
            st.write(f"This is the largest of {len(event)} flags in a row, counted as one event.")
        alert = day.alerts[event["speed_kn"].idxmax()]
        st.markdown(f"**Confidence: {alert['confidence']}**  \n{alert['confidence_reason']}")
        st.markdown("**Speed the ship reported, against speed needed**")
        st.altair_chart(speed_chart(largest, limit), width="stretch")
        st.caption(f"The white line is the {limit:g} knot limit.")
        st.markdown("**Possible causes, in no order of likelihood**\n"
                    + "\n".join(f"- {cause[0].upper()}{cause[1:]}" for cause in POSSIBLE_CAUSES))
        st.caption("The rule can't tell these apart, or say which of the two reports is wrong.")

    with st.container(border=True):
        st.subheader(f"Evidence for event {chosen}, {largest.vessel_ref}")
        st.dataframe(_evidence_table(event), hide_index=True)
        st.caption(f"Rule: {RULE_ID}, version {RULE_VERSION}. File rows point to the two reports "
                   f"in {day.source_file}.")
    _downloads(day)
    cleaning_details(day)
