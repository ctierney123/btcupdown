"""Parse numbers that arrive as strings or as floats."""


class LooseNumber:
    """Read an API number.

    Kalshi sends some prices as strings and some strikes as floats.
    An empty string and a null both mean the field is absent.
    """

    def as_float(self, value: object) -> float | None:
        """Return a float, or None when the field is empty."""
        if value is None or value == "":
            return None
        return float(value)
