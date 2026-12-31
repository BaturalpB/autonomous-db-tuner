"""SQL-free, unit-explicit operator contract shared by every presentation channel."""
from datetime import datetime, timezone
from math import isfinite
import re
import json

from decision_budget import Limits, OPS
from executor46 import Sample
from shadow_record import digest
from watchdog47 import STATES

REASONS = frozenset(("invalid_observation","wal_per_write","wal_per_second","write_p95_ms",
    "index_bytes","tps","write_regression","no_read_gain","nonpositive_reward","identity",
    "missing_observation","stale_or_stopped","outstanding_job","postcheck","restart","quarantine",
    "sweep","operator","physical_check","unknown","expired","inactive","audit","catalog",
    "evidence","gap","stale_measurement","incomplete","sample",
    *("regression_"+op for op in OPS),*("small_sample_"+op for op in OPS)))
RULES = {
    "gap":"Ardışık iki tam ölçüm gerekli.",
    "stale_measurement":"Son kayıt yaşı 0–900 saniye arasında olmalı.",
    "incomplete":"İstatistikler erişilebilir ve kapsam tam olmalı.",
    "sample":"Kapsam eksik. LIMIT dışındaki yükü kontrol edin.",
    "expired":"İzin süresi doldu veya şema ya da izin nesli değişti.",
    "inactive":"Yürütme kapalı veya 30 saniyelik denetçi süresi aşıldı.",
    "audit":"Olay kopyası eşleşmeli ve yaşı en fazla 30 saniye olmalı.",
    "catalog":"Fiziksel indeks kimliği eşleşmiyor. Elle inceleyin.",
    "evidence":"Son tam ölçümde aynı fiziksel aday ve sorgu aileleri bulunmalı.",
    "identity":"İndeks kimliği değişti.", "operator":"Operatör reddetti.",
    "restart":"Denetçi yeniden başladı.", "quarantine":"Hedef karantinada.",
    "no_read_gain":"Okuma kazancı sıfırın üzerinde olmalı.",
    "nonpositive_reward":"Net ödül sıfırın üzerinde olmalı.",
    "invalid_observation":"Ölçüm veya eşleşme geçersiz.",
    "stale_or_stopped":"İzin eskidi veya hedef durduruldu.",
    "missing_observation":"60 saniye içinde sonuç alınamadı.",
    "outstanding_job":"Hedefte açık uygulama var.",
    "postcheck":"İşlem sonrası kontroller geçilemedi.",
    "sweep":"Denetçi süre veya yetki değişikliği saptadı.",
    "unknown":"Durum için yetkili incelemesi gerekli.",
    "physical_check":"Fiziksel işlem doğrulanamadı.",
    "write_regression":"Yazma P95 artış sınırı %10.",
    "tps":"TPS önceki değer ve alt sınırın altına düşmemeli.",
    **{"regression_"+op:op.upper()+" P95 artış sınırı %10." for op in OPS},
    **{"small_sample_"+op:op.upper()+" için en az 20 yazma gerekli." for op in OPS}}


def safe(value,pattern):
    if not re.fullmatch(pattern,value):
        raise ValueError("Unexpected field")
    return value


def number(value):
    if value is not None and (type(value) not in (float,int) or not isfinite(value)):
        raise ValueError("Invalid measurement")
    return value


def state(value):
    if value not in STATES:
        raise ValueError("Unexpected state")
    return value


def age(stamp):
    return (datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds()


def metrics(job):
    body = job["request"]
    spec = body["spec"]
    candidate = spec["candidate"]
    columns = [safe(x,r"[a-z][a-z0-9_]{0,62}") for x in
               [candidate["schema"],candidate["table"],*candidate["columns"]]]
    families = [safe(v,"[a-f0-9]{16}") for v in body.get("families",[])]
    limits = Limits.model_validate(spec["limits"])
    post = job["post"] or {}
    before = Sample.model_validate_json(json.dumps(body["before"])).window
    after = None
    if post.get("sample"):
        after = Sample.model_validate_json(json.dumps(post["sample"])).window
    a,b = before.metrics(),after.metrics() if after else {}
    ddl = job["ddl"] or {}
    values = []

    def row(key,label,kind,unit,value,baseline=None,limit=None,rule="max"):
        values.append(dict(key=key,label=label,kind=kind,unit=unit,value=number(value),
                           baseline=number(baseline),limit=number(limit),rule=rule))

    row("cost_gain","Plan maliyeti kazancı","estimate","%",body.get("cost_gain_pct"))
    row("clone_gain","Okuma kazancı","simulation","%",body["gain_pct"],limit=0,rule="positive")
    row("clone_bytes","Klon indeksi","simulation","B",body["clone_bytes"],limit=limits.index_bytes)
    row("read","Toplam okuma","measured","ms",after.read_total_ms if after else None,before.read_total_ms)
    row("gain","Okuma kazancı","measured","%",100*(1-after.read_total_ms/before.read_total_ms)
        if after else None,limit=0,rule="positive")
    for key,label,unit in (("write_p95_ms","Yazma P95","ms"),("wal_per_write","WAL / yazma","B"),
                           ("wal_per_second","WAL hızı","B/s"),("index_bytes","İndeks alanı","B")):
        row(key,label,"measured",unit,b.get(key),a[key],getattr(limits,key))
    row("tps","İşlem hızı","measured","TPS",b.get("tps"),a["tps"],max(a["tps"],limits.min_tps),"min")
    for i,op in enumerate(OPS):
        row(op,op.upper()+" P95","measured","ms",after.tails[i] if after else None,
            before.tails[i],before.tails[i]*1.10)
    for op,name in (("create","Oluşturma"),("drop","Kaldırma")):
        row(op+"_wal",name+" WAL farkı","measured","B",ddl.get(op+"_wal_bytes"))
        row(op+"_lock",name+" kilit alma","measured","ms",ddl.get(op+"_lock_ms"))
    reasons = list(post.get("reasons",[]))
    if job["reason"] not in (None,"ok"):
        reasons.append(job["reason"])
    return dict(relation=".".join(columns[:2]),columns=columns[2:],families=families,metrics=values,
                reasons=[r if r in REASONS else "unknown" for r in reasons])


def decision(raw,source,profile,ident,role,audit,health):
    job = raw["job"]
    actions = []
    blockers = []
    detail = None
    if not raw["live"]:
        blockers.append("inactive")
    if audit["status"]!="current":
        blockers.append("audit")
    if source["period"]!="complete":
        blockers.append("gap")
    if source["statistics"]!="available" or not source["resolved"]:
        blockers.append("incomplete")
    if source["excluded"]:
        blockers.append("sample")
    if source["captured_at"] is None or not 0<=age(source["captured_at"])<=900:
        blockers.append("stale_measurement")
    if job:
        body = job["request"]
        if digest(body)!=job["id"] or body["spec"]["target_id"]!=ident:
            raise ValueError("Wrong job")
        detail = dict(metrics(job),id=job["id"],state=state(job["state"]),
                      expires=job["expires"],changed=job["changed"])
        if job["state"] in ("pending","approved"):
            if not raw["fresh"]:
                blockers.append("expired")
            if not detail["families"] or not any(
                    row["design"]==digest(body["spec"]["candidate"]) and
                    set(detail["families"])<=set(row["families"]) for row in source["candidates"]):
                blockers.append("evidence")
            if job["state"]=="pending":
                if not blockers:
                    actions.append("approve")
                actions.append("reject")
            else:
                actions.append("cancel")
        if job["state"] in ("applied","verified","review"):
            if not raw["matching"]:
                blockers.append("catalog")
            elif raw["live"] and audit["status"]=="current":
                actions.append("undo")
    if not raw["stopped"]:
        actions.append("stop")
    reasons = list(dict.fromkeys(blockers+(detail or {}).get("reasons",[])))
    thresholds = {m["key"]:f'{m["label"]} üst sınırı {m["limit"]} {m["unit"]}.'
                  for m in (detail or {}).get("metrics",[]) if m["limit"] is not None}
    return dict(version="4.8.19",profile=profile,target=ident,role=role,source=source,health=health,
                generation=raw["generation"],seq=raw["seq"],live=raw["live"],stopped=raw["stopped"],
                heartbeat=raw["beat"],audit=audit,job=detail,actions=actions if role=="reviewer" else [],
                jobs=[dict(id=safe(j["id"],"[a-f0-9]{64}"),state=state(j["state"])) for j in raw["jobs"] or []],
                events=[dict(seq=e["seq"],job=e["job"],state=state(e["state"]),at_us=e["at_us"])
                        for e in raw["events"] or []],
                reasons=[dict(code=r,text=RULES.get(r,thresholds.get(r,RULES["unknown"]))) for r in reasons])
