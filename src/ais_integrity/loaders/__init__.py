"""Loaders: one file per data source. Each one turns its source into the common record.

Rules only ever see the common record, so a new source needs a new loader and no rule changes.
"""

# The common record. Every loader returns a table with exactly these columns, in this order.
COMMON_COLUMNS = [
    "ship_id",             # text, as broadcast. Real ID: mask it before anything public.
    "time_utc",            # UTC timestamp. Missing if the source value couldn't be read.
    "latitude",            # decimal degrees
    "longitude",           # decimal degrees
    "reported_speed_kn",   # knots, as broadcast. Missing is not zero.
    "course_deg",          # degrees, as broadcast
    "ship_type",           # AIS ship type code
    "source_name",         # which data source
    "source_file",         # which file
    "source_row",          # line number in that file. The header is line 1.
]


class LoadError(ValueError):
    """The file can't be loaded safely. Better to stop than to return partial data."""
