"""Errors raised by the HTTP clients."""


class MissingResource(Exception):
    """The server reported that the requested file or row does not exist."""
