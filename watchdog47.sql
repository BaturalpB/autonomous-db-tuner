-- Supplied only to the table owner during DBA provisioning.
CREATE TABLE tuner46.audit47(
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job text, state text NOT NULL, occurred timestamptz NOT NULL
);
INSERT INTO tuner46.audit47(job,state,occurred)
  SELECT job,state,occurred FROM (
    SELECT job,state,occurred,seq FROM tuner46.events
    UNION ALL SELECT NULL,'stopped',occurred,0 FROM tuner46.stops
  ) history ORDER BY occurred,seq;

CREATE FUNCTION tuner46.audit_event() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
  IF TG_TABLE_NAME='events' THEN
    INSERT INTO tuner46.audit47(job,state,occurred) VALUES(NEW.job,NEW.state,NEW.occurred);
  ELSE
    INSERT INTO tuner46.audit47(state,occurred) VALUES('stopped',NEW.occurred);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER audit_job AFTER INSERT ON tuner46.events
  FOR EACH ROW EXECUTE FUNCTION tuner46.audit_event();
CREATE TRIGGER audit_stop AFTER INSERT ON tuner46.stops
  FOR EACH ROW EXECUTE FUNCTION tuner46.audit_event();

CREATE FUNCTION tuner46.sweep(expected text, startup boolean) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
SET lock_timeout='500ms' AS $$
DECLARE
  cfg tuner46.control%ROWTYPE;
  interrupted boolean; unsafe boolean; n int;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' OR startup IS NULL THEN
    RAISE EXCEPTION 'invalid sweep';
  END IF;
  PERFORM pg_advisory_xact_lock(46009,1);
  SELECT * INTO STRICT cfg FROM tuner46.control FOR UPDATE;
  IF session_user IS DISTINCT FROM cfg.watcher THEN RAISE EXCEPTION 'denied'; END IF;
  interrupted := startup OR cfg.heartbeat IS NULL OR cfg.heartbeat NOT BETWEEN
      statement_timestamp()-interval '30 seconds' AND statement_timestamp();
  cfg.heartbeat := statement_timestamp();
  unsafe := cfg.spec->>'target_id' IS DISTINCT FROM expected
      OR cfg.database_oid IS DISTINCT FROM (SELECT oid FROM pg_database WHERE datname=current_database())
      OR cfg.system_id IS DISTINCT FROM (SELECT system_identifier::text FROM pg_control_system())
      OR pg_is_in_recovery() OR NOT tuner46.operable(cfg);
  IF unsafe AND (cfg.enabled OR NOT cfg.stopped) THEN
    INSERT INTO tuner46.stops DEFAULT VALUES;
  END IF;
  UPDATE tuner46.control SET enabled=enabled AND NOT unsafe,stopped=stopped OR unsafe,
      heartbeat=cfg.heartbeat,generation=generation+(interrupted OR (unsafe AND enabled))::int
      RETURNING * INTO cfg;
  WITH changes AS (
    SELECT id, CASE
      WHEN state IN ('pending','approved') AND
           (NOT cfg.enabled OR cfg.stopped OR expires<=clock_timestamp()
            OR permit IS DISTINCT FROM to_jsonb(cfg)-'enabled'-'stopped'-'heartbeat'
            OR stamp IS DISTINCT FROM tuner46.signature((cfg.spec->>'table_oid')::oid)) THEN 'denied'
      WHEN state='applied' AND (interrupted OR unsafe OR stopped_now OR stale) THEN 'review'
      WHEN state='undo_requested' AND (interrupted OR unsafe OR stopped_now OR stale) THEN 'manual'
      END AS next_state
    FROM tuner46.jobs CROSS JOIN LATERAL
      (SELECT cfg.stopped OR NOT cfg.enabled AS stopped_now,
              changed<clock_timestamp()-interval '60 seconds' AS stale) s
    WHERE state IN ('pending','approved','applied','undo_requested')
  ), updated AS (
    UPDATE tuner46.jobs j SET state=c.next_state,changed=clock_timestamp()
    FROM changes c WHERE j.id=c.id AND c.next_state IS NOT NULL RETURNING j.id,j.state
  )
  INSERT INTO tuner46.events(job,state,reason)
    SELECT id,state,CASE WHEN unsafe THEN 'quarantine' WHEN interrupted THEN 'restart'
                         ELSE 'sweep' END FROM updated;
  GET DIAGNOSTICS n=ROW_COUNT;
  RETURN jsonb_build_object('changed',n,'gap',interrupted,'quarantine',unsafe,
    'stopped',cfg.stopped,'matched',cfg.spec->>'target_id' IS NOT DISTINCT FROM expected,
    'attention',(SELECT count(*) FROM tuner46.jobs WHERE state IN ('review','manual')));
END $$;
REVOKE ALL ON FUNCTION tuner46.sweep(text,boolean),tuner46.audit_event() FROM PUBLIC;
REVOKE ALL ON TABLE tuner46.audit47 FROM PUBLIC;
