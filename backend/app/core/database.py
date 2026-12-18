"""SQLite database URL helpers.

The backend persists scan-history metadata in SQLite. ``DATABASE_URL`` follows
the SQLAlchemy-style forms used elsewhere in this project:

* ``sqlite:///:memory:``       -> in-memory database
* ``sqlite:///relative.db``    -> relative file path
* ``sqlite:////abs/path.db``   -> absolute POSIX path
* ``sqlite:///C:/data/db``     -> absolute Windows path
"""

DEFAULT_DATABASE_URL = "sqlite:///./data/plant_health.db"


def parse_sqlite_url(url: str) -> str:
    """Return the SQLite file path (or ``:memory:``) for a ``sqlite`` URL.

    Raises ``ValueError`` for unsupported schemes or malformed values.
    """
    value = url.strip()
    scheme, separator, rest = value.partition("://")
    if not separator or scheme.lower() != "sqlite":
        raise ValueError(
            "Only SQLite DATABASE_URL values are supported "
            "(for example sqlite:///./data/plant_health.db)."
        )
    if rest in ("", "/", ":memory:", "/:memory:"):
        return ":memory:"
    if rest.startswith("//"):
        # sqlite:////abs/path.db -> /abs/path.db
        return rest[1:]
    if rest.startswith("/"):
        # sqlite:///relative.db -> relative.db, sqlite:///C:/data.db -> C:/data.db
        return rest[1:]
    return rest


def normalize_database_url(value: object) -> object:
    """Normalize the ``DATABASE_URL`` setting (empty/unset -> default path)."""
    if value is None:
        return DEFAULT_DATABASE_URL
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return DEFAULT_DATABASE_URL
        parse_sqlite_url(stripped)
        return stripped
    return value
