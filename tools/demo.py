"""Три сценария на данных отдельного нового гостя. Записи остаются для просмотра."""

import secrets
from app.db import connect
from tools.race import swipe


def run():
    key = secrets.token_hex(4).upper()
    uid = "NEW-" + key
    with connect() as db:
        customer = db.execute(
            """INSERT INTO ski.customers(full_name,phone,birth_date)
            VALUES ('Гость Демонстрационный',%s,'1999-02-01') RETURNING id""",
            ("+78" + str(secrets.randbelow(10**9)).zfill(9),),
        ).fetchone()["id"]
        p = db.execute(
            """SELECT ski.issue_pass(%s,%s,'RIDES',3,
            current_date,current_date,'STANDARD') AS pass_id""",
            (customer, uid),
        ).fetchone()["pass_id"]
        print("1. Оформлен гость", customer, "ски-пасс", p, "карта", uid)
    with connect() as db:
        for gate in (3, 1, 2):
            event = swipe(db, gate, uid)
            print("2. Вход", gate, event["status"], event["reason_code"] or "")
    with connect() as db:
        new = "NEXT-" + key
        db.execute("SELECT ski.replace_card(%s,%s,%s)", (p, uid, new))
        print("3. Замена на", new, "Старая карта", swipe(db, 1, uid)["reason_code"])
        print(
            "Остаток",
            db.execute("SELECT remaining FROM ski.v_pass_usage WHERE id=%s", (p,)).fetchone()[
                "remaining"
            ],
        )
