"""Immutable per-target PostgreSQL configuration and connection factory."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values
import psycopg

ENV_FILE = Path(__file__).with_name(".env")


@dataclass(frozen=True, slots=True)
class DatabaseSettings:
    dsn: str = field(repr=False)
    timeout: int = 5
    search_path: tuple[str, ...] = ()

    def __post_init__(self):
        if type(self.timeout) is not int or not 1 <= self.timeout <= 300:
            raise ValueError("Invalid connection timeout")
        if not isinstance(self.dsn, str) or not self.dsn.strip() or "\x00" in self.dsn:
            raise ValueError("Invalid PostgreSQL settings")
        try:
            params = psycopg.conninfo.conninfo_to_dict(self.dsn)
            for port in params.get("port", "").split(","):
                if port and not 1 <= int(port) <= 65535:
                    raise ValueError
        except (psycopg.Error, ValueError):
            raise ValueError("Invalid PostgreSQL settings") from None

    @classmethod
    def from_env(cls, environ=None, *, env_file=None):
        values = dotenv_values(env_file, interpolate=False) if env_file is not None else {}
        values.update(os.environ if environ is None else environ)
        for key in ("DATABASE_URL", "TUNER_DSN"):
            if values.get(key):
                return cls(values[key])
        return cls(psycopg.conninfo.make_conninfo(
            user="tuner", host="127.0.0.1", port=5432, dbname="tunerdb",
            password=values.get("POSTGRES_PASSWORD")))

    @classmethod
    def resolve(cls, value):
        if value is None:
            return DEFAULT
        return value if isinstance(value, cls) else cls(value)

    def connect(self):
        try:
            return psycopg.connect(self.dsn, autocommit=True, prepare_threshold=None,
                                   connect_timeout=self.timeout)
        except psycopg.Error:
            raise psycopg.OperationalError("PostgreSQL connection failed") from None


# Compatibility default. Explicit profiles never modify the process environment.
DEFAULT = DatabaseSettings.from_env(env_file=ENV_FILE)
DSN = DEFAULT.dsn
