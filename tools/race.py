"""Воспроизводимый опыт с двумя независимыми подключениями в одноразовой БД."""

from datetime import datetime
import os
from uuid import uuid4
import psycopg
from app.db import connect
from tools.manage import admin


def swipe(db, gate, uid, request_id=None, when=None):
    event = db.execute(
        "SELECT ski.check_access(%s,%s,%s,%s) AS id",
        (gate, uid, request_id or uuid4(), when or datetime.now().astimezone()),
    ).fetchone()
    return db.execute("SELECT * FROM ski.access_events WHERE id=%s", (event["id"],)).fetchone()


def run():
    if not os.environ["PGDATABASE"].startswith("ski_lab_"):
        raise RuntimeError("Только для изолированного эксперимента")
    # Демонстрация уязвимого алгоритма на двух физических соединениях.
    # Используем одну и ту же копию предварительного остатка в обеих транзакциях.
    with admin() as a, admin() as b:
        a.execute(
            "CREATE TABLE ski.race_example(id int PRIMARY KEY, balance int CHECK(balance>=0))"
        )
        a.execute("INSERT INTO ski.race_example VALUES (1,1)")
        a.commit()
        first = a.execute("SELECT balance FROM ski.race_example WHERE id=1").fetchone()[0]
        second = b.execute("SELECT balance FROM ski.race_example WHERE id=1").fetchone()[0]
        assert first == second == 1
        a.execute("UPDATE ski.race_example SET balance=%s WHERE id=1", (first - 1,))
        a.commit()
        b.execute("UPDATE ski.race_example SET balance=%s WHERE id=1", (second - 1,))
        b.commit()
        final = b.execute("SELECT balance FROM ski.race_example").fetchone()[0]
        print(
            f"Контроль. A и Б прочитали {first} и {second}. Два разрешения, остаток {final}. Потеря обновления."
        )
        assert final == 0
        b.commit()
        a.execute("DROP TABLE ski.race_example")

    with connect() as a, connect() as b:
        assert a.info.backend_pid != b.info.backend_pid
        print(
            "Разные PID серверных процессов. Уровень",
            a.execute("SHOW transaction_isolation").fetchone()["transaction_isolation"],
        )
        for i, commit_first in enumerate([True, False]):
            uid = "RACE-" + str(i)
            p = a.execute(
                """SELECT ski.issue_pass(1,%s,'RIDES',1,
                current_date,current_date,'STANDARD') AS pass_id""",
                (uid,),
            ).fetchone()
            a.commit()
            assert swipe(a, 1, uid)["status"] == "APPROVED"
            nonce, when = uuid4(), datetime.now().astimezone()
            try:
                b.execute("SET LOCAL lock_timeout='120ms'")
                swipe(b, 2, uid, nonce, when)
                raise AssertionError("Ожидался конфликт")
            except psycopg.errors.LockNotAvailable as ex:
                b.rollback()
                print("Б. Конфликт", ex.sqlstate, "и ROLLBACK")
            if commit_first:
                a.commit()
            else:
                a.rollback()
            decision = swipe(b, 2, uid, nonce, when)
            b.commit()
            approved = a.execute(
                "SELECT rides,remaining FROM ski.v_pass_usage WHERE id=%s", (p["pass_id"],)
            ).fetchone()
            print(
                "A",
                "COMMIT" if commit_first else "ROLLBACK",
                "Б после повтора",
                decision["status"],
                decision["reason_code"] or "",
                "Проходов",
                approved["rides"],
                "Остаток",
                approved["remaining"],
            )
            assert approved == {"rides": 1, "remaining": 0}
            assert decision["status"] == ("DENIED" if commit_first else "APPROVED")
            a.commit()
    print("Обе ветви завершены. Лимит не превышен.")
