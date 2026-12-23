"""The position anomalies page: why was this flagged, and what else could explain it?"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from ais_integrity.app import map as maps
from ais_integrity.app.data import MINUTES_AROUND_EVENT, ScreenDay
from ais_integrity.app.shared import cleaning_details, day_caption, street_map_toggle
from ais_integrity.export import FORMATS
from ais_integrity.rules.impossible_speed import POSSIBLE_CAUSES, RULE_ID, RULE_VERSION


def _event_name(event: pd.DataFrame) -> str:
    first = event.iloc[0]
    count = len(event)
    return (f"Event {first.event} · {first.vessel_ref} · {first.time_start:%H:%M} UTC · "
            f"{count} flag{'s' if count > 1 else ''}")


def _step(change: int, last: int) -> None:
    st.session_state.event = min(max(st.session_state.event + change, 1), last)


def _choose_event(flags: pd.DataFrame) -> int:
    names = {number: _event_name(event) for number, event in flags.groupby("event")}
    last = len(names)
    if st.session_state.get("event") not in names:
        st.session_state.event = 1
    picker, back, forward = st.columns([4, 1, 1], vertical_alignment="bottom")
    picker.selectbox("Event to review", list(names), format_func=names.get, key="event")
    chosen = st.session_state.event
    back.button("Previous", on_click=_step, args=(-1, last), disabled=chosen == 1,
                width="stretch")
    forward.button("Next", on_click=_step, args=(1, last), disabled=chosen == last,
                   width="stretch")
    return chosen


def speed_chart(flag, speed_limit: float) -> alt.LayerChart:
    """The speeds the ship reported beside the speed it needed, with the limit as a line."""
    rows = pd.DataFrame({
        "what": ["Reported before", "Reported after", "Needed"],
        "knots": [flag.reported_speed_start_kn, flag.reported_speed_end_kn, flag.speed_kn],
        "color": ["#0B4A7A", "#0B4A7A", "#B93C00"],
    })
    # A missing speed must read as missing, not as zero.
    rows["label"] = [f"{k:.0f} knots" if pd.notna(k) else "Not given" for k in rows["knots"]]
    longest = max(float(flag.speed_kn), speed_limit) * 1.25  # leaves room for the labels
    base = alt.Chart(rows).encode(y=alt.Y("what:N", sort=None, title=None,
                                          axis=alt.Axis(labelFontSize=14, labelLimit=160,
                                                        ticks=False, domain=False)))
    bars = base.mark_bar(size=18, cornerRadiusEnd=4).encode(
        x=alt.X("knots:Q", title=None, axis=None, scale=alt.Scale(domain=[0, longest])),
        color=alt.Color("color:N", scale=None), tooltip=["what:N", "label:N"])
    labels = base.transform_calculate(at="isValid(datum.knots) ? datum.knots : 0").mark_text(
        align="left", dx=6, fontSize=14, color="#17232E").encode(x="at:Q", text="label:N")
    limit = alt.Chart(pd.DataFrame({"knots": [speed_limit]})).mark_rule(
        color="#17232E", strokeWidth=2).encode(x="knots:Q")
    return (bars + limit + labels).properties(height=120)


def _evidence_table(event: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "From (UTC)": event["time_start"].dt.strftime("%H:%M:%S"),
        "To (UTC)": event["time_end"].dt.strftime("%H:%M:%S"),
        "Gap (s)": event["gap_s"].astype(int),
        "Distance (nm)": event["distance_nm"].round(2),
        "Speed needed (kn)": event["speed_kn"].round(0).astype(int),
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

    chosen = _choose_event(day.flags)
    event = day.flags[day.flags["event"] == chosen]
    largest = event.loc[event["speed_kn"].idxmax()]

    left, right = st.columns([3, 2], gap="medium")
    with left.container(border=True):
        zoom_column, street_column = st.columns(2)
        zoom = zoom_column.toggle("Zoom to this event", value=True, key="zoom")
        street_map = street_map_toggle(street_column)
        view = maps.view_of_area(day.settings.area)
        if zoom:
            view = maps.view_of([*event["latitude_start"], *event["latitude_end"]],
                                [*event["longitude_start"], *event["longitude_end"]])
        layers = [*maps.ship_layers(day.pieces, day.nearby[chosen]), maps.place_layer(),
                  *maps.flag_layers(day.flags, chosen)]
        st.pydeck_chart(maps.make_deck(layers, view, street_map), height=maps.MAP_HEIGHT)
        st.caption("Rings joined by an orange line are a flagged pair. Filled rings are the event "
                   "you chose. The thick navy line is where that ship was from "
                   f"{MINUTES_AROUND_EVENT} minutes before to {MINUTES_AROUND_EVENT} minutes "
                   "after. Thin blue lines are all tracks of the day.")
    with right.container(border=True):
        st.subheader(f"Why event {chosen} was flagged")
        st.write(largest.why.split(" Possible causes:")[0])
        if len(event) > 1:
            st.write(f"This is the largest of {len(event)} flags in a row, counted as one event.")
        alert = day.alerts[event["speed_kn"].idxmax()]
        st.markdown(f"**Confidence: {alert['confidence']}**  \n{alert['confidence_reason']}")
        st.markdown("**Speed the ship reported, against speed needed**")
        st.altair_chart(speed_chart(largest, limit), width="stretch")
        st.caption(f"The black line is the {limit:g} knot limit.")
        st.markdown("**Possible causes, in no order of likelihood**\n"
                    + "\n".join(f"- {cause[0].upper()}{cause[1:]}" for cause in POSSIBLE_CAUSES))
        st.caption("The rule can't tell these apart, or say which of the two reports is wrong.")

    st.subheader(f"Evidence for event {chosen}, {largest.vessel_ref}")
    st.dataframe(_evidence_table(event), hide_index=True)
    st.caption(f"Rule: {RULE_ID}, version {RULE_VERSION}. File rows point to the two reports in "
               f"{day.source_file}.")
    _downloads(day)
    cleaning_details(day)
