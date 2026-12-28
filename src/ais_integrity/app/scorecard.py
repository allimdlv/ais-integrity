"""The scorecard page: how often is the rule right, and where does it fail?"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from ais_integrity.app import map as maps
from ais_integrity.app.colors import ACCENT, INK, PAGE
from ais_integrity.app.data import MINUTES_AROUND, ScreenDay, Source, load_score, load_verdicts
from ais_integrity.app.shared import (cleaning_details, day_caption, picker, street_map_toggle)
from ais_integrity.app.tracks import build_pieces
from ais_integrity.inject import PlantingError
from ais_integrity.score import ALREADY_FLAGGED, CAUGHT, NOT_JUDGED, TOO_SLOW, DayScore
from ais_integrity.rules.impossible_speed import round_speed
from ais_integrity.score.hand_check import SheetError
from ais_integrity.score.results import ResultError

ROLES = {
    "build": "**Practice result, build day.** The code was written while looking at this day, so "
             "this is not the test result.",
    "set_limit": "**Practice result, limit-setting day.** This day is for choosing the speed "
                 "limit, so this is not the test result.",
    "final_test": "**Final test.** This day was kept closed until the limit was locked.",
    "other": "**Not one of the three test days.** Treat this as an extra look, not as a result.",
}
GROUPS = {"moving": "Moving ships", "still": "Still ships"}
# One light and one dark, so that they differ without color too. The flag color is left out.
GROUP_COLORS = {"Moving ships": ACCENT, "Still ships": "#4A8FC2"}


def page(source: Source, day: ScreenDay) -> None:
    st.title("Scorecard")
    day_caption(day)
    try:
        score = load_score(source)
    except (PlantingError, ResultError) as e:
        st.warning(f"**Nothing has been scored.** {e}")
        return

    settings = day.settings
    st.info(f"{ROLES[day.role]} Speed limit {settings.speed_limit_knots:g} knots, "
            f"{'locked' if settings.limit_locked else 'not locked yet'}.")

    totals = score.planted["outcome"].value_counts()
    missed = int(totals.get(TOO_SLOW, 0) + totals.get(NOT_JUDGED, 0))
    for column, name, value in zip(st.columns(4), (
            "Planted jumps caught", "Planted jumps missed", "Flags on untouched data",
            "Those flags, per ship per day"), (
            f"{totals.get(CAUGHT, 0):,}", f"{missed:,}", f"{score.flags:,}",
            f"{score.flags_per_ship:.2f}")):
        column.metric(name, value, border=True)

    left, right = st.columns([3, 2], gap="medium")
    with left.container(border=True):
        st.subheader("Caught, by size of the jump")
        st.altair_chart(size_chart(score.by_size), width="stretch")
        st.caption("Small jumps are planted on purpose, although most of them should be missed: "
                   "they need less speed than the limit.")
    with right:
        with st.container(border=True):
            _missed(score, settings)
        with st.container(border=True):
            _untouched(source, day, score)

    with st.container(border=True):
        st.subheader("Caught and missed, in numbers")
        st.dataframe(size_table(score.by_size), hide_index=True)
    _explore(day, score)
    with st.container(border=True):
        st.subheader("What this score does not show")
        st.markdown(
            "- **Why** a report was wrong. The rule only sees that two reports don't fit.\n"
            "- How the rule does on slow drifts, false identities, or jumps out of the area. The "
            "loader drops reports outside the area before the rule can see them.\n"
            "- Weekends, winter, or other places. The test days are three Wednesdays in one bay.")
    cleaning_details(day)


def size_chart(by_size: pd.DataFrame) -> alt.LayerChart:
    rows = pd.DataFrame({
        "size": [f"{size:g}" for size in by_size["jump_nm"]],
        "ships": by_size["group"].map(GROUPS), "share": by_size["share_caught"],
        "count": [f"{c} of {s}" for c, s in zip(by_size[CAUGHT], by_size["scored"])],
    })
    base = alt.Chart(rows).encode(
        x=alt.X("size:N", sort=None, title="Distance moved (nautical miles)",
                axis=alt.Axis(labelAngle=0, ticks=False)),
        xOffset=alt.XOffset("ships:N", sort=list(GROUP_COLORS)),
        y=alt.Y("share:Q", title=None, scale=alt.Scale(domain=[0, 1.05], nice=False),
                axis=alt.Axis(format="%", values=[0, 0.5, 1], domain=False, ticks=False)),
        tooltip=[alt.Tooltip("ships:N", title="Ships"),
                 alt.Tooltip("size:N", title="Nautical miles"),
                 alt.Tooltip("count:N", title="Caught")])
    bars = base.mark_bar(cornerRadiusEnd=4, stroke=PAGE, strokeWidth=2).encode(
        color=alt.Color("ships:N", title=None, legend=alt.Legend(orient="top", labelFontSize=14),
                        scale=alt.Scale(domain=list(GROUP_COLORS),
                                        range=list(GROUP_COLORS.values()))))
    labels = base.mark_text(dy=-8, fontSize=12, color=INK).encode(
        text=alt.Text("share:Q", format=".0%"))
    return (bars + labels).properties(height=320).configure_axis(labelFontSize=13, titleFontSize=13)


def size_table(by_size: pd.DataFrame) -> pd.DataFrame:
    """Caught and missed side by side. "Left out" appears only when it is needed."""
    columns = {CAUGHT: "caught", "missed": "missed"}
    if by_size[ALREADY_FLAGGED].any():
        columns[ALREADY_FLAGGED] = "left out"
    wide = by_size.assign(missed=by_size[TOO_SLOW] + by_size[NOT_JUDGED]).pivot(
        index="jump_nm", columns="group", values=list(columns))
    table = pd.DataFrame({"Jump (nautical miles)": [f"{size:g}" for size in wide.index]})
    for group, name in GROUPS.items():
        for column, word in columns.items():
            table[f"{name}: {word}"] = wide[column, group].to_numpy()
    return table


def _missed(score: DayScore, settings) -> None:
    totals = score.planted["outcome"].value_counts()
    st.subheader("Why jumps were missed")
    st.markdown(
        f"- **{totals.get(TOO_SLOW, 0):,}** needed less than {score.speed_limit_knots:g} knots.\n"
        f"- **{totals.get(NOT_JUDGED, 0):,}** had no report within "
        f"{settings.longest_gap_minutes:g} minutes, so they were not judged.")
    if left_out := totals.get(ALREADY_FLAGGED, 0):
        st.caption(f"Left out of the score: {left_out:,}. The rule had already flagged the report "
                   "before the jump was planted.")


def _untouched(source: Source, day: ScreenDay, score: DayScore) -> None:
    st.subheader("Flags on untouched data")
    st.write(f"{score.flags:,} flags in {score.events:,} events, on {score.ships_flagged:,} of "
             f"{score.ships:,} ships. They are **possible** false alarms. Real traffic has no "
             "answer key, so only a hand check can tell.")
    try:
        verdicts = load_verdicts(source, day)
    except SheetError as e:
        st.warning(str(e))
        return
    if verdicts is None:
        st.markdown("**Checked by hand: none yet.** Start with `ais-review`.")
        return
    done = verdicts.total() - verdicts["not checked"]
    st.markdown(f"**Checked by hand: {done} of {verdicts.total()}.** Looks wrong: "
                f"{verdicts['wrong']}. Looks like a false alarm: {verdicts['false alarm']}. "
                f"Can't tell: {verdicts["can't tell"]}.")


def _explore(day: ScreenDay, score: DayScore) -> None:
    st.subheader("Look at the planted jumps")
    st.write("**This project planted these positions in a copy of the data.** No ship sent them.")
    show = st.segmented_control("Show", ["Missed", "Caught"], default="Missed", required=True,
                                key="plant-show")
    planted = score.planted
    planted = planted[planted["outcome"].isin(
        [CAUGHT] if show == "Caught" else [TOO_SLOW, NOT_JUDGED])]
    if planted.empty:
        st.write("There are none.")
        return
    names = {row.Index: f"{row.plant_id} · {row.jump_nm:g} nm · {GROUPS[row.group].lower()} · "
                        f"{row.vessel_ref}" for row in planted.itertuples()}
    plant = planted.loc[picker("Planted jump", names, key="plant")]
    pairs = day.pairs_after_planting(plant)

    left, right = st.columns([3, 2], gap="medium")
    with left.container(border=True):
        street_map = street_map_toggle()
        track = build_pieces(day.track_near(plant.vessel_ref, plant.time_utc, plant.time_utc),
                             day.settings.longest_gap_minutes)
        view = maps.view_of(
            [plant.latitude_original, plant.latitude_planted, *pairs["latitude_start"],
             *pairs["latitude_end"]],
            [plant.longitude_original, plant.longitude_planted, *pairs["longitude_start"],
             *pairs["longitude_end"]], space=2)
        layers = [*maps.ship_layers(day.pieces, track), maps.place_layer(),
                  *maps.plant_layers(plant, pairs)]
        st.pydeck_chart(maps.make_deck(layers, view, street_map), height=440)
        st.caption("Hollow square: where the ship really reported. Filled diamond: where the copy "
                   "puts it. Lines to the reports before and after are pink-red if the rule flagged "
                   f"them. The thick lime line is the real track, {MINUTES_AROUND} minutes either "
                   "way.")
    with right.container(border=True):
        caught = plant.outcome == CAUGHT
        st.subheader("Caught" if caught else "Missed")
        needed, limit = plant.needed_speed_kn, day.settings.speed_limit_knots
        if pd.isna(needed):
            st.write(f"No report within {day.settings.longest_gap_minutes:g} minutes, so the rule "
                     "could not judge it.")
        else:
            st.write(f"The planted position needs **{round_speed(needed, limit):g} knots**. "
                     f"The limit is {limit:g}, so the rule {'flags' if caught else 'does not flag'} it.")
        st.markdown(f"**From the answer key**\n- Moved {plant.jump_nm:g} nautical miles\n"
                    f"- The ship was {'moving' if plant.group == 'moving' else 'lying still'}\n"
                    f"- {plant.time_utc:%H:%M:%S} UTC, file row {plant.source_row}")
        if not pairs.empty:
            st.dataframe(pd.DataFrame({
                "Pair": ["Jump away" if end == plant.source_row else "Jump back"
                         for end in pairs["source_row_end"]],
                "Gap (s)": pairs["gap_s"].astype(int),
                "Speed needed (kn)": [
                    f"{round_speed(speed, limit):g}" if pd.notna(speed) else "Not judged"
                    for speed in pairs["speed_kn"]],
                "Flagged": ["Yes" if flagged else "No" for flagged in pairs["flagged"]],
            }), hide_index=True, column_config={
                "Speed needed (kn)": st.column_config.Column(alignment="right")})
