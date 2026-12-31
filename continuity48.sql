-- Serialize capture starts with both approval and physical execution.
CREATE TABLE IF NOT EXISTS tuner46.guard48(
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), marker name,
    attempt uuid, previous_run uuid, completed uuid, ready boolean NOT NULL DEFAULT false,
    started timestamptz);
DELETE FROM tuner46.guard48;
INSERT INTO tuner46.guard48 DEFAULT VALUES;
CREATE OR REPLACE FUNCTION tuner46.mark48(token uuid, finished uuid, previous uuid, target text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
SET lock_timeout='500ms' AS $$
DECLARE cfg tuner46.control%ROWTYPE;
BEGIN
    PERFORM pg_advisory_xact_lock(46009,1);
    SELECT * INTO STRICT cfg FROM tuner46.control;
    IF token IS NULL OR session_user IS DISTINCT FROM (SELECT marker FROM tuner46.guard48)
       OR cfg.database_oid IS DISTINCT FROM (SELECT oid FROM pg_database WHERE datname=current_database())
       OR cfg.system_id IS DISTINCT FROM (SELECT system_identifier::text FROM pg_control_system())
       OR pg_is_in_recovery() THEN RAISE EXCEPTION 'invalid measurement binding'; END IF;
    IF finished IS NULL THEN
        UPDATE tuner46.guard48 SET previous_run=completed,completed=NULL,attempt=token,
            ready=false,started=clock_timestamp();
        WITH expired AS (UPDATE tuner46.jobs SET state='denied',changed=clock_timestamp()
            WHERE state='approved' RETURNING id)
        INSERT INTO tuner46.events(job,state,reason)
            SELECT id,'denied','stale_measurement' FROM expired;
    ELSE
        UPDATE tuner46.guard48 SET completed=finished,attempt=NULL,
            ready=previous IS NOT NULL AND previous IS NOT DISTINCT FROM previous_run AND finished<>previous
            WHERE attempt=token AND target=cfg.spec->>'target_id';
        IF NOT FOUND THEN RAISE EXCEPTION 'superseded measurement'; END IF;
    END IF;
END $$;
REVOKE ALL ON FUNCTION tuner46.mark48(uuid,uuid,uuid,text) FROM PUBLIC;
