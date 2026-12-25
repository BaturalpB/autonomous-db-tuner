import os

import psycopg
import pytest

from simulator import optimization_session


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL is unset")
def test_postgres_index_rollback():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, connect_timeout=5) as db:
        assert db.execute("SELECT 1").fetchone() == (1,)
        db.execute("CREATE TEMP TABLE tuner_probe (value integer)")
        probe = "SELECT to_regclass('pg_temp.tuner_probe_idx') IS NOT NULL"
        with optimization_session(db):
            db.execute("INSERT INTO pg_temp.tuner_probe VALUES (42)")
            db.execute("CREATE INDEX tuner_probe_idx ON pg_temp.tuner_probe (value)")
            assert db.execute(probe).fetchone()[0]
        assert not db.execute(probe).fetchone()[0]
        assert db.execute("SELECT count(*) FROM pg_temp.tuner_probe").fetchone() == (0,)
