"""Воспроизводимые планы и замеры в изолированной БД. Анализ не меняет основную схему."""

from pathlib import Path
from statistics import median
import csv
import json
import os
from app.queries import REPORTS
from tools.manage import SQL, admin

INDEXES = ["evt_card_ok", "evt_gate_time", "evt_denial"]
EXPLAIN = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "


def timed(db, query, params):
    def one():
        return db.execute(EXPLAIN + query, params, prepare=False).fetchone()[0][0]

    one()
    plans = [one() for _ in range(5)]
    return sorted(plans, key=lambda p: p["Execution Time"])[2], [p["Execution Time"] for p in plans]


def insertion(db):
    # Ровно те же 2000 строк по очереди передаются пустым копиям таблицы.
    # LIKE INCLUDING ALL копирует индексы и CHECK, но не внешние ключи.
    results = []
    for i in range(6):
        db.execute("CREATE TEMP TABLE insert_probe (LIKE ski.access_events INCLUDING ALL)")
        plan = db.execute(
            EXPLAIN
            + """INSERT INTO insert_probe OVERRIDING SYSTEM VALUE
            SELECT * FROM ski.access_events ORDER BY id DESC LIMIT 2000"""
        ).fetchone()[0][0]
        results.append(plan["Execution Time"])
        db.execute("DROP TABLE insert_probe")
    return results[1:]


def run(rows, output):
    if not os.environ["PGDATABASE"].startswith("ski_lab_") or not 100000 <= rows <= 5000000:
        raise ValueError("Используйте лабораторную БД и 100000–5000000 событий")
    output = Path(output)
    (output / "plans").mkdir(exist_ok=True, parents=True)
    stats = []
    with admin(autocommit=True) as db:
        db.execute("SET jit=off")
        db.execute("SET max_parallel_workers_per_gather=0")
        db.execute("DROP INDEX ski.evt_card_ok, ski.evt_gate_time, ski.evt_denial")
        script = (SQL / "load_perf.sql").read_text(encoding="utf-8")
        with db.transaction():
            for statement in script.split(";"):
                if statement.strip():
                    db.execute(statement, {"rows": rows, "cards": max(2000, (rows + 99) // 100)})
        db.execute("VACUUM (ANALYZE) ski.access_events")
        db.execute("ANALYZE ski.pass_credentials")
        db.execute("ANALYZE ski.ski_passes")
        total = db.execute("SELECT count(*) FROM ski.access_events").fetchone()[0]
        assert total == rows + 1920
        version = db.execute("SHOW server_version").fetchone()[0]
        pid = db.execute(
            "SELECT ski_pass_id FROM ski.pass_credentials WHERE credential_uid='PERF-111'"
        ).fetchone()[0]
        params = {"pass_id": pid, "gate_id": 4, "reason": "UNKNOWN_CARD"}
        summary = {
            "pg": version,
            "rows_added": rows,
            "rows_total": total,
            "parameters": params,
            "shared_buffers": db.execute("SHOW shared_buffers").fetchone()[0],
            "measurements": stats,
        }
        by_query = {}
        for stage in ("before", "after"):
            if stage == "after":
                db.execute((SQL / "migrations" / "006_indexes.sql").read_text(encoding="utf-8"))
            for code in (8, 9, 10):
                query = REPORTS[code][1]
                data = db.execute(query, params).fetchall()
                if stage == "before":
                    by_query[code] = data
                else:
                    assert data == by_query[code] and data
                plan, series = timed(db, query, params)
                path = output / "plans" / f"q{code:02}_{stage}.json"
                path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
                root = plan["Plan"]
                stat = dict(
                    query=code,
                    stage=stage,
                    ms=plan["Execution Time"],
                    hits=root["Shared Hit Blocks"],
                    reads=root["Shared Read Blocks"],
                    rows=root["Actual Rows"],
                    series=series,
                )
                stats.append(stat)
                print(stat)
            values = insertion(db)
            summary["insert_" + stage] = dict(ms=median(values), series=values)
        sizes = {
            idx: db.execute("SELECT pg_relation_size(%s::regclass)", ("ski." + idx,)).fetchone()[0]
            for idx in INDEXES
        }
        summary["index_bytes"] = sizes
    print("Событий", total, "Вставка до и после", summary["insert_before"], summary["insert_after"])
    print("Индексы в байтах", sizes)
    (output / "benchmark.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (output / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(
            ["Запрос", "До, мс", "После, мс", "До, блоков", "После, блоков", "Ускорение"]
        )
        for a, b in zip(stats[:3], stats[3:]):
            writer.writerow(
                [
                    a["query"],
                    a["ms"],
                    b["ms"],
                    a["hits"] + a["reads"],
                    b["hits"] + b["reads"],
                    round(a["ms"] / b["ms"], 2),
                ]
            )
