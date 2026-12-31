-- Installed in the operator database by the NOLOGIN owner. No new table grants.
DROP FUNCTION IF EXISTS tuner46.console48(text,text,text,bigint,text,bigint);
CREATE OR REPLACE FUNCTION tuner46.console48(expected text, k text, cmd text, gen bigint,
                                            prior text, last_seq bigint, observed uuid DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
SET lock_timeout='500ms' AS $$
DECLARE
  cfg tuner46.control%ROWTYPE;
  j tuner46.jobs%ROWTYPE;
  matching boolean; current_seq bigint; live boolean; response jsonb;
BEGIN
  IF cmd NOT IN ('read','approve','reject','cancel','undo','stop') OR cmd IS NULL THEN
    RAISE EXCEPTION 'invalid action';
  END IF;
  IF cmd NOT IN ('read','stop') THEN PERFORM pg_advisory_xact_lock(46009,1); END IF;
  IF cmd='read' THEN
    SELECT * INTO STRICT cfg FROM tuner46.control;
  ELSE
    SELECT * INTO STRICT cfg FROM tuner46.control FOR UPDATE;
  END IF;
  IF session_user<>cfg.reviewer OR cfg.spec->>'target_id' IS DISTINCT FROM expected
     OR cfg.database_oid IS DISTINCT FROM (SELECT oid FROM pg_database WHERE datname=current_database())
     OR cfg.system_id IS DISTINCT FROM (SELECT system_identifier::text FROM pg_control_system())
     OR pg_is_in_recovery() THEN RAISE EXCEPTION 'invalid binding'; END IF;
  IF cmd<>'read' AND gen IS DISTINCT FROM cfg.generation THEN RAISE EXCEPTION 'stale'; END IF;
  IF cmd='stop' THEN
    IF cfg.stopped THEN RAISE EXCEPTION 'stale'; END IF;
    RETURN tuner46.operation('','stop','{}');
  END IF;
  SELECT COALESCE(max(seq),0) INTO current_seq FROM tuner46.audit47;
  SELECT * INTO j FROM tuner46.jobs WHERE k IS NULL OR id=k ORDER BY changed DESC,id LIMIT 1;
  IF k IS NOT NULL AND j.id IS NULL THEN RAISE EXCEPTION 'stale'; END IF;
  live := cfg.enabled AND NOT cfg.stopped AND tuner46.operable(cfg);
  matching := COALESCE((tuner46.index_info(cfg.spec->'candidate'->>'schema','t46_'||left(j.id,40))-'bytes')
      =(j.owned-'bytes') AND j.permit->'spec'->'candidate'=cfg.spec->'candidate',false);
  IF cmd<>'read' THEN
    IF k IS NULL OR j.state IS DISTINCT FROM prior OR
      NOT (CASE cmd
        WHEN 'approve' THEN j.state='pending' AND current_seq=last_seq AND last_seq IS NOT NULL AND live
        WHEN 'reject' THEN j.state='pending'
        WHEN 'cancel' THEN j.state='approved'
        WHEN 'undo' THEN j.state IN ('applied','verified','review') AND matching AND live
      END) THEN RAISE EXCEPTION 'stale'; END IF;
    response := tuner46.operation(k,cmd,jsonb_build_object('confirm',k,'run',observed));
    RETURN jsonb_build_object('state',response->>'state');
  END IF;
  RETURN jsonb_build_object('generation',cfg.generation,'seq',current_seq,'live',live,
    'stopped',cfg.stopped,'beat',cfg.heartbeat,'measurement',(SELECT completed FROM tuner46.guard48 WHERE ready AND started BETWEEN clock_timestamp()-interval '900 seconds' AND clock_timestamp()),'matching',matching,
    'fresh',COALESCE(j.expires>clock_timestamp() AND
        j.permit=to_jsonb(cfg)-'enabled'-'stopped'-'heartbeat' AND
        j.stamp=tuner46.signature((cfg.spec->>'table_oid')::oid),false),
    'job',CASE WHEN j.id IS NOT NULL THEN jsonb_build_object('id',j.id,'state',j.state,
      'changed',j.changed,'expires',j.expires,'request',j.sealed,'post',j.observation,'ddl',j.ddl,
      'reason',(SELECT reason FROM tuner46.events WHERE job=j.id ORDER BY seq DESC LIMIT 1)) END,
    'jobs',(SELECT jsonb_agg(x) FROM (SELECT id,state FROM tuner46.jobs
         ORDER BY changed DESC,id LIMIT 100) x),
    'events',(SELECT jsonb_agg(e) FROM (SELECT seq,job,state,
         (extract(epoch FROM occurred)*1000000)::bigint AS at_us FROM tuner46.audit47
         ORDER BY seq DESC LIMIT 100) e));
END $$;
REVOKE ALL ON FUNCTION tuner46.console48(text,text,text,bigint,text,bigint,uuid) FROM PUBLIC;
