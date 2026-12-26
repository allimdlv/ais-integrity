"""The position anomalies page: why was this flagged, and what else could explain it?"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from ais_integrity.app import map as maps
from ais_integrity.app.data import MINUTES_AROUND, ScreenDay
from ais_integrity.app.shared import (cleaning_details, day_caption, street_map_toggle,
                                      table_picker)
from ais_integrity.export import FORMATS
from ais_integrity.rules.impossible_speed import (POSSIBLE_CAUSES, RULE_ID, RULE_VERSION,
                                                 round_speed)


EVENT_LIST_HEIGHT = 560


def _key(meaning: str, color: str, width: int, ring: str = "") -> str:
    """One entry of the map key: a line, with a ring at each end if `ring` gives its fill."""
    end = (f'<span style="width:12px;height:12px;border-radius:50%;border:2px solid {color};'
           f'background:{ring}"></span>') if ring else ""
    line = f'<span style="width:22px;height:{width}px;background:{color}"></span>'
    return ('<span style="display:inline-flex;align-items:center;margin-right:24px">'
            f'{end}{line}{end}<span style="margin-left:8px">{meaning}</span></span>')


# The same marks and colors as in map.py.
MAP_KEY = '<div style="display:flex;flex-wrap:wrap;row-gap:8px;font-size:14px">' + "".join([
    _key("Other flagged pair", "#BF3F06", 2, ring="#FFFFFF"),
    _key("Chosen event", "#BF3F06", 4, ring="#BF3F06"),
    _key("Chosen ship", "#0B5A94", 4),
    _key("All tracks", "#7C94A6", 2),
]) + "</div>"


def event_table(day: ScreenDay) -> pd.DataFrame:
    """One line per event, the highest speed first. An event shows its largest flag."""
    flags = day.flags.assign(confidence=[a["confidence"].capitalize() for a in day.alerts])
    largest = flags.loc[flags.groupby("event")["speed_kn"].idxmax()]
    largest = largest.sort_values(["speed_kn", "event"], ascending=[False, True])
    return pd.DataFrame({
        "Event": largest["event"], "Time": largest["time_start"].dt.strftime("%H:%M"),
        "Ship": largest["vessel_ref"],
        "Knots": [round_speed(speed, limit) for speed, limit in
                  zip(largest["speed_kn"], largest["speed_limit_kn"])],
        "Confidence": largest["confidence"],
    }).reset_index(drop=True)


def speed_chart(flag, speed_limit: float) -> alt.LayerChart:
    """The speeds the ship reported beside the speed it needed, with the limit as a line."""
    rows = pd.DataFrame({
        "what": ["Reported before", "Reported after", "Needed"],
        "knots": [flag.reported_speed_start_kn, flag.reported_speed_end_kn, flag.speed_kn],
        "color": ["#0B5A94", "#0B5A94", "#BF3F06"],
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
        align="left", dx=6, fontSize=14, color="#15202B").encode(x="at:Q", text="label:N")
    limit = alt.Chart(pd.DataFrame({"knots": [speed_limit]})).mark_rule(
        color="#15202B", strokeWidth=2).encode(x="knots:Q")
    name = alt.Chart(pd.DataFrame({"knots": [speed_limit], "label": [f"Limit {speed_limit:g}"]})
                     ).mark_text(baseline="bottom", fontSize=13, color="#15202B").encode(
        x="knots:Q", y=alt.value(-4), text="label:N")
    return (bars + limit + labels + name).properties(height=150)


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
    st.write("Keep these files private. Ship IDs are masked, but exact times and positions can "
             "be matched to NOAA's public file.")
    uses = {"jsonl": ("JSON Lines", "for security tools"), "csv": ("CSV", "for spreadsheets"),
            "geojson": ("GeoJSON", "for maps")}
    for ending, convert in FORMATS.items():
        name, use = uses[ending]
        st.download_button(f"{name}, {use}", convert(day.alerts), width="stretch",
                           file_name=f"alerts.{ending}", on_click="ignore")


def _summary(day: ScreenDay) -> str:
    def count(number: int, thing: str) -> str:
        return f"{number:,} {thing}{'' if number == 1 else 's'}"

    return (f"**{count(day.rule.events, 'event')} to review**, from "
            f"{count(day.rule.flags, 'flag')} on {day.rule.ships_flagged:,} of "
            f"{count(len(day.ships), 'ship')}.")


def page(day: ScreenDay) -> None:
    limit = day.settings.speed_limit_knots
    heading, export = st.columns([5, 1], vertical_alignment="bottom")
    with heading:
        st.title("Position anomalies")
        day_caption(day)
    if day.flags.empty:
        st.info(f"No pair of reports needed more than {limit:g} knots. The rule found nothing. "
                "That does not mean that every report is right.")
        _counting(day)
        cleaning_details(day)
        return
    with export.popover("Export alerts", width="stretch"):
        _downloads(day)

    events = event_table(day)
    left, middle, right = st.columns([11, 13, 10], gap="medium")
    with left:
        st.write(_summary(day))
        row = table_picker(events, "event", EVENT_LIST_HEIGHT, {
            "Event": st.column_config.NumberColumn(width=52),
            "Time": st.column_config.TextColumn(width=52, help="UTC"),
            "Knots": st.column_config.NumberColumn(
                width=58, help="The speed needed between the two reports"),
        })
        st.caption("Highest speed first. Choose a row to see it on the map, or a heading to sort.")
    chosen = int(events["Event"].iloc[row])
    event = day.flags[day.flags["event"] == chosen]
    largest = event.loc[event["speed_kn"].idxmax()]
    with middle:
        _event_map(day, event, chosen, largest.vessel_ref)
    with right:
        _why(day, event, chosen, largest)

    st.subheader(f"Evidence for event {chosen}, {largest.vessel_ref}")
    st.dataframe(_evidence_table(event), hide_index=True)
    st.caption(f"Rule: {RULE_ID}, version {RULE_VERSION}. File rows point to the two reports "
               f"in {day.source_file}.")
    _counting(day)
    cleaning_details(day)


def _event_map(day: ScreenDay, event: pd.DataFrame, chosen: int, vessel_ref: str) -> None:
    near = day.pieces_near(vessel_ref, event["time_start"].min(), event["time_end"].max())
    # The switches sit below the map but decide what the map shows.
    map_place = st.container()
    st.html(MAP_KEY)
    zoom_column, street_column = st.columns(2)
    zoom = zoom_column.toggle("Zoom to this event", value=True, key="zoom")
    street_map = street_map_toggle(street_column)
    view = maps.view_of_area(day.settings.area)
    if zoom:
        view = maps.view_of([*event["latitude_start"], *event["latitude_end"]],
                            [*event["longitude_start"], *event["longitude_end"]])
    layers = [*maps.ship_layers(day.pieces, near), maps.place_layer(),
              *maps.flag_layers(event if zoom else day.flags, chosen)]
    map_place.pydeck_chart(maps.make_deck(layers, view, street_map), height=maps.MAP_HEIGHT)
    st.caption(f"The chosen ship is shown {MINUTES_AROUND} minutes either way. The coast is "
               "approximate.")


def _why(day: ScreenDay, event: pd.DataFrame, chosen: int, largest) -> None:
    limit = day.settings.speed_limit_knots
    st.subheader(f"Event {chosen} needed {round_speed(largest.speed_kn, limit):g} knots")
    st.write(largest.why.split(" Possible causes:")[0])
    if len(event) > 1:
        st.caption(f"This is the largest of {len(event)} flags in a row, counted as one event.")
    st.altair_chart(speed_chart(largest, limit), width="stretch")
    alert = day.alerts[event["speed_kn"].idxmax()]
    st.markdown(f"**{alert['confidence'].capitalize()} confidence.** {alert['confidence_reason']}")
    st.markdown("**Possible causes, in no order of likelihood**\n"
                + "\n".join(f"- {cause[0].upper()}{cause[1:]}" for cause in POSSIBLE_CAUSES))
    st.caption("The rule can't tell these apart, or say which of the two reports is wrong.")


def _counting(day: ScreenDay) -> None:
    limit, gap = day.settings.speed_limit_knots, day.settings.longest_gap_minutes
    with st.expander(f"How flags are counted: {day.rule.judged:,} pairs of reports judged"):
        st.write(f"A flag means two neighbouring reports from one ship need more than {limit:g} "
                 "knots. Flags in a row count as one event. "
                 f"{day.rule.over_longest_gap:,} pairs were more than {gap:g} minutes apart, so "
                 "they were not judged.")
