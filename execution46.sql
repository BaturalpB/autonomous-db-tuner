-- Installed inside one DBA transaction as the allowlisted table's NOLOGIN owner.
-- Only operation() is callable by login roles. No freeform SQL crosses the boundary.
CREATE TABLE tuner46.control (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    enabled boolean NOT NULL DEFAULT false,
    stopped boolean NOT NULL DEFAULT true,
    generation bigint NOT NULL DEFAULT 1,
    boot_at bigint NOT NULL DEFAULT (extract(epoch FROM pg_postmaster_start_time())*1000000)::bigint,
    watcher name, heartbeat timestamptz,
    system_id text NOT NULL, database_oid oid NOT NULL,
    spec jsonb NOT NULL, baseline jsonb NOT NULL,
    witness name NOT NULL, reviewer name NOT NULL, worker name NOT NULL,
    CHECK (witness<>reviewer AND reviewer<>worker AND witness<>worker)
);
CREATE TABLE tuner46.stops(
    actor name DEFAULT session_user, occurred timestamptz DEFAULT clock_timestamp()
);
CREATE TABLE tuner46.jobs (
    id text PRIMARY KEY CHECK(id ~ '^[a-f0-9]{64}$'),
    sealed jsonb NOT NULL, permit jsonb NOT NULL, stamp jsonb NOT NULL,
    expires timestamptz NOT NULL, state text NOT NULL,
    approved_by name, owned jsonb, observation jsonb, ddl jsonb,
    changed timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE tuner46.events (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job text NOT NULL REFERENCES tuner46.jobs,
    actor name NOT NULL DEFAULT session_user, state text NOT NULL, reason text NOT NULL,
    occurred timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION tuner46.signature(t oid) RETURNS jsonb LANGUAGE sql STABLE
SET search_path = pg_catalog, pg_temp AS $$
  SELECT jsonb_build_array(c.oid,c.relowner,c.relfilenode,c.relkind,c.relpersistence,
    (SELECT jsonb_agg(jsonb_build_array(a.attnum,a.attname,a.atttypid,a.atttypmod,
              a.attcollation,a.attnotnull,a.attisdropped,a.attgenerated) ORDER BY a.attnum)
     FROM pg_attribute a WHERE a.attrelid=t AND a.attnum>0),
    (SELECT jsonb_agg(jsonb_build_array(i.indexrelid,i.indisvalid,i.indisready,
              pg_get_indexdef(i.indexrelid)) ORDER BY i.indexrelid)
     FROM pg_index i WHERE i.indrelid=t),
    (SELECT jsonb_agg(pg_get_constraintdef(k.oid) ORDER BY k.oid)
     FROM pg_constraint k WHERE k.conrelid=t OR k.confrelid=t))
  FROM pg_class c WHERE c.oid=t
$$;

CREATE FUNCTION tuner46.index_info(ns text, idx text) RETURNS jsonb LANGUAGE sql STABLE
SET search_path = pg_catalog, pg_temp AS $$
  SELECT jsonb_build_object('oid',c.oid::bigint,'owner',c.relowner::bigint,
    'node',c.relfilenode::bigint,'table',i.indrelid::bigint,
    'definition',pg_get_indexdef(i.indexrelid),'valid',i.indisvalid AND i.indisready AND i.indislive,
    'bytes',pg_relation_size(c.oid))
  FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
  JOIN pg_index i ON i.indexrelid=c.oid
  WHERE n.nspname=ns AND c.relname=idx
$$;

-- Defence in depth: even a direct function call must include a bounded telemetry window.
-- The witness is trusted for the provenance of telemetry, as with the external disk probe.
CREATE FUNCTION tuner46.in_budget(s jsonb, lim jsonb, physical bigint)
RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
  WITH v AS (SELECT s->'window' AS w)
  SELECT COALESCE((s->>'errors')::int=0 AND (s->>'waiting_locks')::int=0
    AND (s->>'free_bytes')::bigint>=2*(lim->>'index_bytes')::bigint
    AND w->'committed'='true'::jsonb AND (w->>'index_bytes')::bigint=physical
    AND physical BETWEEN 0 AND (lim->>'index_bytes')::bigint
    AND jsonb_array_length(w->'counts')=3
    AND (SELECT min(n::int)>=20 AND sum(n::int)=(w->>'writes')::int
         FROM jsonb_array_elements_text(w->'counts') c(n))
    AND (w->>'reads')::int>0 AND (w->>'writes')::int>0
    AND (w->>'elapsed_s')::numeric>0 AND (w->>'read_total_ms')::numeric>0
    AND (w->>'write_p95_ms')::numeric>0
    AND (w->>'write_p95_ms')::numeric<=(lim->>'write_p95_ms')::numeric
    AND (w->>'wal_bytes')::bigint>0
    AND (w->>'wal_bytes')::numeric<=(lim->>'wal_per_write')::numeric*(w->>'writes')::int
    AND (w->>'wal_bytes')::numeric<=(lim->>'wal_per_second')::numeric*(w->>'elapsed_s')::numeric
    AND (w->>'reads')::int+(w->>'writes')::int >= (lim->>'min_tps')::numeric*(w->>'elapsed_s')::numeric,
    false) FROM v
$$;

CREATE OR REPLACE FUNCTION tuner46.operable(c tuner46.control) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
    SELECT c.boot_at=(extract(epoch FROM pg_postmaster_start_time())*1000000)::bigint
      AND (c.watcher IS NULL OR COALESCE(c.heartbeat BETWEEN statement_timestamp()-interval '30 seconds'
          AND statement_timestamp(),false))
      AND 3=(SELECT count(*) FROM pg_roles r WHERE r.rolname IN (c.witness,c.worker,c.reviewer)
           AND rolcanlogin AND NOT rolsuper AND has_schema_privilege(r.oid,'tuner46','USAGE')
           AND has_function_privilege(r.oid,'tuner46.operation(text,text,jsonb)','EXECUTE'))
$$;

CREATE OR REPLACE FUNCTION tuner46.operation(k text, op text, arg jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
SET lock_timeout = '500ms' AS $$
DECLARE
  cfg tuner46.control%ROWTYPE;
  j tuner46.jobs%ROWTYPE;
  ns text; tab text; idx text; keys text; rel oid;
  info jsonb; why text := 'ok'; next_state text;
  mark pg_lsn; stamp_start timestamptz; lock_ms numeric;
  permit jsonb; live boolean; same_object boolean;
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'read committed required';
  END IF;
  IF op IS DISTINCT FROM 'stop' THEN
    PERFORM pg_advisory_xact_lock(46009,1);
  END IF;
  SELECT * INTO STRICT cfg FROM tuner46.control;
  IF NOT COALESCE(CASE
      WHEN op IN ('request','observe') THEN session_user=cfg.witness
      WHEN op IN ('approve','reject','cancel','undo','stop') THEN session_user=cfg.reviewer
      WHEN op IN ('apply','revert','reconcile') THEN session_user=cfg.worker
      WHEN op='inspect' THEN session_user IN (cfg.reviewer,cfg.witness,cfg.worker)
    END,false) THEN RAISE EXCEPTION 'role or action denied'; END IF;
  IF cfg.system_id IS DISTINCT FROM (SELECT system_identifier::text FROM pg_control_system())
     OR cfg.database_oid IS DISTINCT FROM (SELECT oid FROM pg_database WHERE datname=current_database())
     OR pg_is_in_recovery() THEN RAISE EXCEPTION 'wrong target'; END IF;
  IF op='stop' THEN
    UPDATE tuner46.control SET stopped=true, generation=generation+1;
    INSERT INTO tuner46.stops DEFAULT VALUES;
    RETURN jsonb_build_object('state','stopped');
  END IF;
  permit := to_jsonb(cfg)-'enabled'-'stopped'-'heartbeat';
  ns := cfg.spec->'candidate'->>'schema';
  tab := cfg.spec->'candidate'->>'table';
  idx := 't46_'||left(k,40);
  SELECT c.oid INTO rel FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
    WHERE n.nspname=ns AND c.relname=tab AND c.relkind='r' AND NOT c.relispartition
      AND c.relpersistence='p' AND c.relowner=current_user::regrole;
  SELECT * INTO j FROM tuner46.jobs WHERE id=k FOR UPDATE;
  IF op='request' AND j.id IS NULL THEN
    IF rel IS NULL OR NOT cfg.enabled OR cfg.stopped OR NOT tuner46.operable(cfg)
        OR (arg->'spec') IS DISTINCT FROM cfg.spec
        OR cfg.baseline IS DISTINCT FROM tuner46.signature(rel)
        OR arg->>'schema_id' IS DISTINCT FROM cfg.spec->>'schema_id'
        OR (arg->>'ttl')::int NOT BETWEEN 1 AND 900
        OR (arg->>'proof_id') IS NULL OR (arg->>'record_id') IS NULL
        OR (arg->'checked') IS DISTINCT FROM 'true'::jsonb
        OR (arg->>'clone_bytes') IS NULL OR (arg->>'clone_bytes')::bigint NOT BETWEEN 1 AND (cfg.spec->'limits'->>'index_bytes')::bigint
        OR NOT tuner46.in_budget(arg->'before',cfg.spec->'limits',0)
        OR (arg->'before'->>'measured_at')::timestamptz IS DISTINCT FROM (arg->>'measured_at')::timestamptz
        OR (arg->>'measured_at')::timestamptz NOT BETWEEN clock_timestamp()-interval '60 seconds' AND clock_timestamp()
        OR (arg->>'measured_at') IS NULL OR (arg->>'ttl') IS NULL THEN
      RAISE EXCEPTION 'permit mismatch';
    END IF;
    INSERT INTO tuner46.jobs(id,sealed,permit,stamp,expires,state)
       VALUES(k,arg,permit,tuner46.signature(rel),
        least(clock_timestamp()+make_interval(secs=>(arg->>'ttl')::int),
              (arg->>'measured_at')::timestamptz+interval '60 seconds'),'pending')
       RETURNING * INTO j;
    next_state := 'pending';
  ELSIF j.id IS NULL THEN
    RAISE EXCEPTION 'unknown operation';
  ELSIF op='request' AND j.sealed IS DISTINCT FROM arg THEN
    RAISE EXCEPTION 'immutable request';
  END IF;
  live := tuner46.operable(cfg) AND cfg.enabled AND NOT cfg.stopped AND permit=j.permit AND clock_timestamp()<j.expires
          AND rel IS NOT NULL AND j.stamp=tuner46.signature(rel);
  info := tuner46.index_info(ns,idx);
  same_object := info IS NOT NULL AND j.owned IS NOT NULL AND
                 (info-'bytes')=(j.owned-'bytes') AND (info->>'table')::oid=rel
                 AND (info->>'valid')::boolean AND j.permit->'spec'->'candidate'=cfg.spec->'candidate';
  IF op IN ('approve','apply') AND to_regclass('tuner46.guard48') IS NOT NULL THEN
    live := live AND EXISTS(SELECT FROM tuner46.guard48 WHERE ready
             AND started BETWEEN clock_timestamp()-interval '900 seconds' AND clock_timestamp()
             AND (op='apply' OR completed::text=arg->>'run'));
  END IF;
  IF op='approve' AND j.state='pending' THEN
    IF live IS NOT TRUE OR arg->>'confirm' IS DISTINCT FROM k THEN
      RAISE EXCEPTION 'approval denied';
    END IF;
    j.approved_by := session_user;
    next_state := 'approved';
  ELSIF op='reject' AND j.state='pending' THEN
    next_state := 'rejected'; why := 'operator';
  ELSIF op='cancel' AND j.state IN ('pending','approved') THEN
    next_state := 'cancelled';
  ELSIF op='apply' AND j.state='approved' THEN
    IF live IS NOT TRUE OR j.approved_by IS DISTINCT FROM cfg.reviewer THEN
      next_state := 'denied'; why := 'stale_or_stopped';
    ELSIF EXISTS(SELECT 1 FROM tuner46.jobs WHERE id<>k AND state IN
               ('applied','review','undo_requested','manual')) THEN
      next_state := 'denied'; why := 'outstanding_job';
    ELSE
      BEGIN
        stamp_start := clock_timestamp();
        EXECUTE format('LOCK TABLE ONLY %I.%I IN SHARE MODE NOWAIT',ns,tab);
        lock_ms := 1000*extract(epoch FROM clock_timestamp()-stamp_start);
        IF to_regclass(format('%I.%I',ns,tab))::oid IS DISTINCT FROM rel
           OR tuner46.signature(rel) IS DISTINCT FROM j.stamp
           OR to_regclass(format('%I.%I',ns,idx)) IS NOT NULL
           OR EXISTS(SELECT 1 FROM pg_index i WHERE i.indrelid=rel AND
             (NOT i.indisvalid OR NOT i.indisready OR
               (i.indpred IS NULL AND i.indexprs IS NULL AND
                 (SELECT jsonb_agg(a.attname ORDER BY x.pos)
                  FROM unnest(i.indkey) WITH ORDINALITY x(num,pos)
                  JOIN pg_attribute a ON a.attrelid=rel AND a.attnum=x.num
                  WHERE x.pos<=jsonb_array_length(cfg.spec->'candidate'->'columns')
                    AND x.pos<=i.indnkeyatts) = cfg.spec->'candidate'->'columns'))) THEN
          RAISE EXCEPTION 'catalog changed';
        END IF;
        SELECT string_agg(format('%I',v),',' ORDER BY pos) INTO keys
          FROM jsonb_array_elements_text(cfg.spec->'candidate'->'columns') WITH ORDINALITY a(v,pos);
        mark := pg_current_wal_insert_lsn();
        EXECUTE format('CREATE INDEX %I ON ONLY %I.%I USING btree (%s)',idx,ns,tab,keys);
        j.owned := tuner46.index_info(ns,idx);
        IF (j.owned->>'valid')::boolean IS NOT TRUE OR (j.owned->>'table')::oid<>rel
          OR (j.owned->>'bytes')::bigint NOT BETWEEN 1 AND (cfg.spec->'limits'->>'index_bytes')::bigint
          OR clock_timestamp()>=j.expires
          OR NOT EXISTS(SELECT 1 FROM tuner46.control c WHERE c.enabled AND NOT c.stopped
             AND to_jsonb(c)-'enabled'-'stopped'-'heartbeat'=j.permit) THEN RAISE EXCEPTION 'physical check failed'; END IF;
        j.ddl := jsonb_build_object('create_wal_bytes',pg_wal_lsn_diff(pg_current_wal_insert_lsn(),mark),
                                    'create_lock_ms',lock_ms);
        next_state := 'applied';
      EXCEPTION WHEN OTHERS THEN
        j.owned := NULL;
        next_state := 'denied'; why := SQLSTATE;
      END;
    END IF;
  ELSIF op='observe' AND j.state='applied' THEN
    j.observation := arg;
    IF same_object IS NOT TRUE THEN
      next_state := 'manual'; why := 'identity';
    ELSIF (arg->>'ok') IS NOT DISTINCT FROM 'true'
       AND (arg->>'measured_at')::timestamptz BETWEEN j.changed AND clock_timestamp()
       AND (arg->>'measured_at')::timestamptz >= clock_timestamp()-interval '60 seconds'
       AND (info->>'bytes')::bigint <= (cfg.spec->'limits'->>'index_bytes')::bigint
       AND tuner46.in_budget(arg->'sample',cfg.spec->'limits',(info->>'bytes')::bigint)
       AND (arg->'sample'->>'measured_at')::timestamptz=(arg->>'measured_at')::timestamptz
       AND NOT EXISTS (SELECT 1 FROM pg_locks WHERE relation=rel AND NOT granted)
       AND clock_timestamp()<=j.changed+interval '60 seconds' AND tuner46.operable(cfg)
       AND permit=j.permit AND NOT cfg.stopped AND cfg.enabled THEN
      next_state := 'verified';
    ELSE
      next_state := 'review'; why := 'postcheck';
    END IF;
  ELSIF op='undo' AND j.state IN ('applied','verified','review') THEN
    IF arg->>'confirm' IS DISTINCT FROM k THEN RAISE EXCEPTION 'undo denied'; END IF;
    next_state := 'undo_requested';
  ELSIF op='revert' AND j.state='undo_requested' THEN
    IF cfg.stopped OR NOT cfg.enabled OR NOT tuner46.operable(cfg)
       OR cfg.boot_at IS DISTINCT FROM (j.permit->>'boot_at')::bigint THEN RAISE EXCEPTION 'stopped'; END IF;
    BEGIN
      stamp_start := clock_timestamp();
      EXECUTE format('LOCK TABLE ONLY %I.%I IN ACCESS EXCLUSIVE MODE NOWAIT',ns,tab);
      lock_ms := 1000*extract(epoch FROM clock_timestamp()-stamp_start);
      info := tuner46.index_info(ns,idx);
      IF clock_timestamp()>j.changed+interval '60 seconds'
        OR same_object IS NOT TRUE OR (info-'bytes') IS DISTINCT FROM (j.owned-'bytes')
        OR to_regclass(format('%I.%I',ns,tab))::oid IS DISTINCT FROM rel THEN
        RAISE EXCEPTION 'identity lost';
      END IF;
      mark := pg_current_wal_insert_lsn();
      EXECUTE format('DROP INDEX %I.%I RESTRICT',ns,idx);
      IF to_regclass(format('%I.%I',ns,idx)) IS NOT NULL THEN RAISE EXCEPTION 'still present'; END IF;
      j.ddl := COALESCE(j.ddl,'{}'::jsonb) || jsonb_build_object(
        'drop_wal_bytes',pg_wal_lsn_diff(pg_current_wal_insert_lsn(),mark),'drop_lock_ms',lock_ms);
      next_state := 'reverted';
    EXCEPTION WHEN OTHERS THEN
      next_state := 'manual'; why := SQLSTATE;
    END;
  ELSIF op='reconcile' THEN
    IF j.state IN ('applied','verified','review','undo_requested') AND same_object IS NOT TRUE THEN
      next_state := 'manual'; why := 'identity';
    ELSIF j.state IN ('pending','approved') AND live IS NOT TRUE THEN
      next_state := 'denied'; why := 'stale_or_stopped';
    ELSIF j.state='applied' AND clock_timestamp()>j.changed+interval '60 seconds' THEN
      next_state := 'review'; why := 'missing_observation';
    END IF;
  END IF;
  IF next_state IS NOT NULL THEN
    UPDATE tuner46.jobs SET state=next_state,approved_by=j.approved_by,owned=j.owned,
           changed=clock_timestamp(),observation=j.observation,ddl=j.ddl WHERE id=k RETURNING * INTO j;
    INSERT INTO tuner46.events(job,state,reason) VALUES(k,j.state,why);
  END IF;
  RETURN jsonb_build_object('id',k,'state',j.state,'expires',j.expires,'changed',j.changed,
          'request',j.sealed,'reviewer',j.approved_by,'index',idx,'owned',j.owned,
          'post',j.observation,'catalog_match',COALESCE((tuner46.index_info(ns,idx)-'bytes')=(j.owned-'bytes'),false));
END
$$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA tuner46 FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA tuner46 FROM PUBLIC;
