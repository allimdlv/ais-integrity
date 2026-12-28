"""The rules page: a legend for the rule, the marks on the map and the results."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from ais_integrity.app import drawings
from ais_integrity.app.shared import READING_WIDTH
from ais_integrity.rules.impossible_speed import POSSIBLE_CAUSES
from ais_integrity.settings import Settings
from ais_integrity.simulate import SCENARIOS

# One simulation for each way it can go, at the limit in config.yaml. A test checks them.
EXAMPLES = {"Catches": "big-jump", "Misses": "drift", "Wrongly flags": "fast-boat"}

NOT_BUILT = {
    "Speed mismatch": "The speed between two reports differs from the speed the ship reported.",
    "Direction mismatch": "The ship moves one way and reports that it is heading another.",
    "Stuck position": "The ship reports that it is moving, but its position doesn't change.",
}


def page(settings: Settings, simulate: Callable[[str], None]) -> None:
    limit, gap = settings.speed_limit_knots, settings.longest_gap_minutes
    st.html(READING_WIDTH)
    st.title("What the rule looks for")
    st.write("Each report is compared with the same ship's last one. A flag means that the two "
             "don't fit. It can't tell you why.")
    main, side = st.columns([5, 2], gap="large")
    with main:
        picture, text = st.columns([2, 3], gap="medium")
        picture.html(drawings.rule())
        with text:
            st.subheader("Impossible speed")
            st.write(f"The ship would have needed **more than {limit:g} knots** to get from its "
                     "last position to this one.")
            for word, key in EXAMPLES.items():
                label, link = st.columns([2, 3], vertical_alignment="center")
                label.caption(word)
                if link.button(f":primary[**{SCENARIOS[key].name}**]", type="tertiary", key=f"example-{key}"):
                    simulate(key)
        st.markdown(
            f"- Reports more than {gap:g} minutes apart are counted, but not judged.\n"
            "- Two reports at the same second are treated as 1 second apart.\n"
            f"- The limit is {'locked' if settings.limit_locked else 'not locked yet'}.")
        st.markdown("**What could cause a flag, in no order of likelihood**\n"
                    + "\n".join(f"- {cause[0].upper()}{cause[1:]}" for cause in POSSIBLE_CAUSES))
        st.subheader("Ideas for version 2")
        st.write("These rules are not in the app, and nothing here has tested them.")
        st.markdown("\n".join(f"- **{name}.** {what}" for name, what in NOT_BUILT.items()))
    with side:
        st.subheader("On the map")
        st.html(drawings.map_key())
        st.subheader("Results")
        st.markdown("**Caught**  \nA report was wrong and the rule flagged it.\n\n"
                    "**Missed**  \nA report was wrong and the rule didn't flag it.\n\n"
                    "**False alarm**  \nNothing was wrong, but the rule flagged it.")
        st.caption("A wrong time counts as a wrong report here. The scorecard for real data only "
                   "plants wrong positions.")
