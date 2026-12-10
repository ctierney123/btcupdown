"""Parse JSON text that an API stored inside a string field."""

import json


class JsonText:
    """Read a value that may already be a list or a JSON list string.

    Gamma stores outcomes and token ids as JSON strings.
    A caller that already decoded the list can pass the list through.
    """

    def as_list(self, value: object) -> list:
        """Return a list, or an empty list when value is missing."""
        if value is None or value == "":
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            loaded = json.loads(value)
            if isinstance(loaded, list):
                return loaded
        raise ValueError("value is not a list")
