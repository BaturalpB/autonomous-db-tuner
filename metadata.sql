-- Run once as the owner on the dedicated metadata database.
BEGIN;
CREATE SCHEMA IF NOT EXISTS tuner_meta;
CREATE TABLE IF NOT EXISTS tuner_meta.instances (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile text NOT NULL,
    cluster_id text NOT NULL,
    database_oid bigint NOT NULL,
    lineage uuid NOT NULL,
    UNIQUE (profile, cluster_id, database_oid, lineage)
);
CREATE TABLE IF NOT EXISTS tuner_meta.runs (
    instance_id uuid NOT NULL REFERENCES tuner_meta.instances(id),
    run_id uuid NOT NULL,
    captured_at timestamptz NOT NULL,
    summary jsonb NOT NULL,
    snapshot jsonb NOT NULL,
    PRIMARY KEY (instance_id, run_id)
);
CREATE INDEX IF NOT EXISTS runs_recent ON tuner_meta.runs
    (instance_id, captured_at DESC, run_id DESC);
COMMIT;
