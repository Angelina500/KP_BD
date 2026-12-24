import os
from uuid import uuid4
from datetime import datetime
from fastapi.testclient import TestClient
import pytest
import psycopg
from app.db import connect
from app.main import app
from app.queries import fetch_report
from tools.manage import ROOT, admin, setup, laboratory
from tools.race import run as race

pytestmark = pytest.mark.skipif(
    not os.environ.get("PGDATABASE", "").startswith("ski_lab_"),
    reason="Тесты допускаются только в лабораторной БД",
)
api = TestClient(app)


def single(sql, params=()):
    with admin() as db:
        return db.execute(sql, params).fetchone()[0]


def issue(uid, **kw):
    d = single("SELECT current_date")
    return api.post(
        "/api/passes",
        json=dict(
            dict(
                customer_id=1,
                uid=uid,
                usage_type="RIDES",
                usage_limit=2,
                valid_from=str(d),
                valid_until=str(d),
            ),
            **kw,
        ),
    )


def scan(uid, gate=1):
    return dict(
        uid=uid,
        turnstile_id=gate,
        device_time=datetime.now().astimezone().isoformat(),
        device_event_id=str(uuid4()),
    )


def swipe(uid, gate=1):
    res = api.post("/api/scan", json=scan(uid, gate))
    assert res.status_code == 200, res.text
    return res.json()


def test_migration_and_replay():
    with laboratory():
        setup(1, lab=True)
        with admin() as db:
            before = db.execute("SELECT * FROM ski.turnstiles ORDER BY id").fetchall()
        assert len(before) == 18 and len(before[0]) == 4
        setup(lab=True)
        setup(lab=True)
        with admin() as db:
            after = db.execute("SELECT * FROM ski.turnstiles ORDER BY id").fetchall()
        assert before == [r[:-1] for r in after] and all(r[-1] for r in after)
        assert single("SELECT count(*) FROM ski.access_events") == 1920


def test_crud_paging_sort_and_validation():
    base = "/api/customers"
    data = dict(full_name="Тестовый Гость", phone="+79200004411", birth_date="1998-06-01")
    result = api.post(base, json=data)
    assert result.status_code == 201
    url = base + "/" + str(result.json()["id"])
    assert api.get(url).json()["full_name"] == data["full_name"]
    assert api.post(base, json=data).status_code == 409
    assert (
        api.put(url, json={**data, "full_name": "Другой Гость"}).json()["full_name"]
        == "Другой Гость"
    )
    assert api.get(base, params={"q": "другой гость"}).json()["items"][0]["phone"] == data["phone"]
    assert api.get(base + "?limit=1&offset=1&direction=asc").json()["items"][0]["id"] == 2
    assert api.get(base + "?sort=bad").status_code == 422
    assert api.delete(url).status_code == 200
    assert api.get(url).status_code == 404
    assert api.delete(base + "/1").status_code == 409
    assert api.post(base, json={**data, "birth_date": "2999-01-01"}).status_code == 422


def test_lifts_gates_documents():
    lift = api.post("/api/lifts", json={"name": "Тестовый"}).json()["id"]
    gate = api.post("/api/gates", json={"lift_id": lift, "serial_number": "TEST-Z"}).json()["id"]
    assert api.put(f"/api/gates/{gate}", json={"in_service": False}).status_code == 200
    assert swipe("DEMO-10", gate)["reason_code"] == "GATE_CLOSED"
    assert api.delete(f"/api/lifts/{lift}").status_code == 409
    assert api.delete(f"/api/gates/{gate}").status_code == 409
    d = api.post(
        "/api/documents",
        json=dict(customer_id=1, document_number="UPD", document_type="STUDENT_ID"),
    ).json()["id"]
    assert issue("STU", benefit_document_id=d).status_code == 422
    assert (
        api.put(f"/api/documents/{d}", json={"verification_status": "VERIFIED"}).status_code == 200
    )
    assert issue("STU", customer_id=2, benefit_document_id=d).status_code == 422
    assert issue("STU", benefit_document_id=d).status_code == 201
    assert api.delete(f"/api/documents/{d}").status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"usage_limit": None},
        {"usage_type": "UNLIMITED"},
        {"usage_type": "DAYS", "usage_limit": 2},
        {"valid_until": "1900-01-01"},
        {"valid_from": "2025-04-30", "valid_until": "2025-05-01"},
        {"usage_limit": 0},
    ],
)
def test_bad_limit_or_dates(changes):
    assert issue("BAD", **changes).status_code == 422


def test_pass_update_delete_audit():
    p = issue("UNDO-1").json()["pass_id"]
    assert api.patch(f"/api/passes/{p}", json={"status": "CANCELLED"}).status_code == 200
    assert api.patch(f"/api/passes/{p}", json={"status": "ACTIVE"}).status_code == 422
    assert api.delete(f"/api/passes/{p}").status_code == 200
    assert api.get(f"/api/passes/{p}").status_code == 404
    ops = single(
        "SELECT array_agg(operation ORDER BY id) FROM ski.audit_log WHERE entity='ski_passes' AND row_id=%s",
        (p,),
    )
    assert ops == ["INSERT", "UPDATE", "DELETE"]
    assert (
        single(
            "SELECT count(*) FROM ski.audit_log WHERE entity='pass_credentials' AND old_data->>'credential_uid'='UNDO-1'"
        )
        == 1
    )


def test_savepoints_batch_and_structural_rollback():
    sample = (ROOT / "examples" / "customers.csv").read_bytes()

    def upload(body):
        return api.post("/api/import/customers", content=body, headers={"Content-Type": "text/csv"})

    reply = upload(sample).json()
    assert [r["line"] for r in reply["accepted"]] == [2, 6]
    assert [r["code"] for r in reply["errors"]] == ["23505", "23514", "FORMAT"]
    assert upload(sample.replace(b"798111", b"793555") + b'"bad').status_code == 422
    assert single("SELECT count(*) FROM ski.customers WHERE phone LIKE '+793555%%'") == 0


def test_issue_rollback_includes_audit():
    sql = "SELECT (SELECT count(*) FROM ski.ski_passes)+(SELECT count(*) FROM ski.audit_log)"
    before = single(sql)
    assert issue("DEMO-10").status_code == 409
    assert single(sql) == before


def test_reissue_rollback_and_success():
    p = issue("TURN-1").json()["pass_id"]
    assert swipe("TURN-1")["status"] == "APPROVED"
    path = f"/api/passes/{p}/replace"
    a = single("SELECT count(*) FROM ski.access_blocks")
    assert api.post(path, json={"old_uid": "TURN-1", "new_uid": "DEMO-10"}).status_code == 409
    assert single("SELECT count(*) FROM ski.access_blocks") == a
    assert (
        single("SELECT status FROM ski.pass_credentials WHERE credential_uid='TURN-1'") == "ACTIVE"
    )
    assert api.post(path, json={"old_uid": "TURN-1", "new_uid": "TURN-2"}).status_code == 200
    assert swipe("TURN-1")["reason_code"] == "BLOCKED"
    assert swipe("TURN-2")["reason_code"] == "REENTRY"
    assert api.get(f"/api/passes/{p}").json()["remaining"] == 1
    assert api.delete(f"/api/passes/{p}").status_code == 409


def test_access_idempotency_reentry():
    p = issue("REPEAT-1").json()["pass_id"]
    data = scan("REPEAT-1")
    a = api.post("/api/scan", json=data).json()
    assert a["status"] == "APPROVED"
    assert api.post("/api/scan", json=data).json() == a
    assert api.post("/api/scan", json={**data, "uid": "DIFFERENT"}).status_code == 409
    assert swipe("REPEAT-1", 2)["reason_code"] == "REENTRY"
    assert api.get(f"/api/passes/{p}").json()["remaining"] == 1
    assert single("SELECT count(*) FROM ski.v_events WHERE ski_pass_id=%s", (p,)) == 2


def test_blocks_vip_unknown_expiry():
    assert swipe("OBSCURE")["reason_code"] == "UNKNOWN_CARD"
    assert swipe("DEMO-10", 3)["reason_code"] == "VIP_ONLY"
    assert swipe("DEMO-VIP", 3)["status"] == "APPROVED"
    assert swipe("DEMO-STOP")["reason_code"] == "BLOCKED"
    assert swipe("HIST-1")["reason_code"] == "OUT_OF_DATE"
    assert swipe("DEMO-DAY", 16)["reason_code"] == "LIFT_CLOSED"
    data = {"customer_id": 8, "reason": "Проверка", "created_by": "Тест"}
    assert api.post("/api/blocks", json={**data, "ski_pass_id": 1}).status_code == 422
    b = api.post("/api/blocks", json=data).json()["id"]
    issue("CHECK-8", customer_id=8)
    assert swipe("CHECK-8")["reason_code"] == "BLOCKED"
    assert api.post(f"/api/blocks/{b}/close").status_code == 200
    assert swipe("CHECK-8")["status"] == "APPROVED"


def test_days_last_day_and_rides():
    # Создаём более ранний проход в тестовой базе. Решение сервер принимает по своим часам.
    for uid, kind in [("DAY-1", "DAYS"), ("RIDE-1", "RIDES")]:
        p = issue(uid, usage_type=kind, usage_limit=1).json()
        with admin() as db:
            db.execute(
                """INSERT INTO ski.access_events(turnstile_id,credential_id,device_event_id,device_time,decided_at,status)
              VALUES (1,%s,%s,now()-interval '6 min',now()-interval '6 min','APPROVED')""",
                (p["card_id"], uuid4()),
            )
        e = swipe(uid)
        if kind == "RIDES":
            assert e["reason_code"] == "LIMIT"
        else:
            same_day = single("SELECT (now()-interval '6 min')::date=current_date")
            assert e["status"] == ("APPROVED" if same_day else "DENIED")
        assert api.get("/api/passes/" + str(p["pass_id"])).json()["remaining"] == 0


def test_one_active_card_and_access_rights():
    with admin() as db, pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("INSERT INTO ski.pass_credentials(ski_pass_id,credential_uid) VALUES(1,'EXTRA')")
    for statement in [
        "DELETE FROM ski.access_events",
        "DELETE FROM ski.audit_log",
        "CREATE TABLE ski.forbidden(id int)",
        "UPDATE ski.pass_credentials SET status='ACTIVE'",
    ]:
        with connect() as db, pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute(statement)
    assert api.get("/health").json()["db_role"] == "ski_app"


def test_reports_fixed_history():
    with connect() as db:
        load = fetch_report(db, 1, 2000)
        row = next(
            i for i in load if str(i["ride_day"]) == "2025-02-04" and i["name"] == "Северный склон"
        )
        assert row["rides"] == 4
        cards = fetch_report(db, 4, 100)
        assert {r["id"] for r in cards if r["id"] <= 240} == {5, 10, 15}
        assert next(r for r in cards if r["id"] == 5)["active_uid"] == "RENEW-5"
        bal = {r["id"]: r["remaining"] for r in fetch_report(db, 5, 1000)}
        assert bal[1] == 4 and bal[3] == 1
        lanes = fetch_report(db, 6, 100)
        assert next(r for r in lanes if r["id"] == 17)["attempts"] == 0
        assert (
            fetch_report(db, 8, pass_id=1)[0]["last_ok"].isoformat() == "2025-01-13T08:53:00+03:00"
        )
    for i in range(1, 12):
        assert api.get(f"/api/reports/{i}").status_code == 200


def test_refresh():
    before = single("SELECT sum(attempts) FROM ski.mv_lift_daily")
    swipe("UNKNOWN-REFRESH")
    assert single("SELECT sum(attempts) FROM ski.mv_lift_daily") == before
    with admin(autocommit=True) as db:
        db.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY ski.mv_lift_daily")
    assert single("SELECT sum(attempts) FROM ski.mv_lift_daily") == single(
        "SELECT count(*) FROM ski.access_events"
    )


def test_two_connections():
    race()


def test_block_card_and_journal():
    ids = issue("BANNED").json()
    item = api.post(
        "/api/blocks",
        json=dict(credential_id=ids["card_id"], reason="Карта утеряна", created_by="Оператор"),
    )
    assert item.status_code == 201
    e = swipe("BANNED")
    assert e["status"] == "DENIED" and e["reason_code"] == "BLOCKED"
    # Предупреждение в ответе API и постоянная запись для оператора.
    assert single("SELECT count(*) FROM ski.access_events WHERE id=%s AND reason_code='BLOCKED'", (e["id"],)) == 1


@pytest.mark.parametrize("seconds,expected", [(295, "DENIED"), (300, "APPROVED")])
def test_interval_and_ignored_denials(seconds, expected):
    uid = "TIME-" + str(seconds)
    p = issue(uid).json()
    with admin() as db:
        db.execute(
            """INSERT INTO ski.access_events(turnstile_id,credential_id,device_event_id,device_time,decided_at,status)
            SELECT 1,%s,%s,t,t,'APPROVED' FROM (SELECT clock_timestamp()-%s*interval '1 second' AS t) a""",
            (p["card_id"], uuid4(), seconds),
        )
    assert swipe(uid, 3)["reason_code"] == "VIP_ONLY"
    assert swipe(uid, 2)["status"] == expected


@pytest.mark.parametrize("duplicate", [True, False])
def test_simultaneous_swipes(duplicate):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from tools.race import swipe as db_swipe

    uid = "RACE-SAME" if duplicate else "RACE-TWO"
    p = issue(uid, usage_limit=1).json()
    barrier = Barrier(2, timeout=5)
    nonce, at = uuid4(), datetime.now().astimezone()

    def worker(gate):
        with connect() as db:
            barrier.wait()
            return db_swipe(db, 1 if duplicate else gate, uid, nonce if duplicate else uuid4(), at)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(worker, [1, 2])
    if duplicate:
        assert a == b and a["status"] == "APPROVED"
    else:
        assert {a["status"], b["status"]} == {"APPROVED", "DENIED"}
    assert api.get("/api/passes/" + str(p["pass_id"])).json()["remaining"] == 0
