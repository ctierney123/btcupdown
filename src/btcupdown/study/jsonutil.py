"""Convert study results into JSON-safe values."""

from __future__ import annotations

import numpy as np


def to_jsonable(value):
    """Convert numpy values and missing numbers into JSON values.

    Non-finite floats become null.
    The report treats null as 'not defined'.
    """
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (np.floating, float)):
        number = float(value)
        if not np.isfinite(number):
            return None
        return number
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    return value
