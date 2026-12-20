"""API локального рабочего места. Весь SQL выполняется от имени ski_app."""

from pathlib import Path
from typing import Literal
import psycopg
from fastapi import FastAPI, Body, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from . import models as m
from .db import connect
from .queries import REPORTS, fetch_report
from .batch import import_customers

STATIC = Path(__file__).parent / "static"
app = FastAPI(
    title="Северный склон",
    version="1.0",
    description="Ски-пассы, проходы и аналитика курорта. Время в ISO 8601 с часовым поясом.",
)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/health", tags=["Система"])
def health():
    with connect() as db:
        return db.execute(
            "SELECT current_user AS db_role, count(*) AS lifts FROM ski.lifts"
        ).fetchone()


@app.exception_handler(psycopg.Error)
async def db_error(request, exc):
    code = exc.sqlstate or "08000"
    status, detail = {
        "23505": (409, "Номер, телефон или UID уже занят"),
        "23503": (409, "Нет связанной записи или на запись уже есть ссылки"),
        "23514": (
            422,
            "Нарушено правило данных. Проверьте даты, лимит, льготу и объект блокировки",
        ),
        "23502": (422, "Не заполнено обязательное поле"),
        "P0001": (409, "Состояние уже изменено или UUID занят другим запросом"),
        "P0002": (404, "Объект не найден или недоступен"),
        "55P03": (409, "Запись занята. Повторите запрос с тем же UUID"),
        "40P01": (409, "Конфликт транзакций. Повторите запрос"),
        "40001": (409, "Конфликт версий. Повторите запрос"),
        "57014": (503, "Истекло время выполнения запроса"),
    }.get(
        code,
        (422, "Проверьте значения полей")
        if code.startswith("22")
        else (503, "База данных недоступна"),
    )
    return JSONResponse(status_code=status, content={"detail": detail, "sqlstate": code})


def result(row):
    if row is None:
        raise HTTPException(404, "Запись не найдена")
    return row


# Параметры запроса не используются как имена таблиц и полей без проверки.
# Маршрут, отношение, поля поиска, ключи сортировки.
CATALOG = {
    "customers": (
        "customers",
        ["full_name", "phone", "email"],
        ["id", "full_name", "registered_at"],
    ),
    "documents": (
        "customer_documents",
        ["document_number", "document_type", "verification_status"],
        ["id", "customer_id", "valid_until"],
    ),
    "lifts": ("lifts", ["name", "status"], ["id", "name", "status"]),
    "gates": ("turnstiles", ["serial_number", "lane_type"], ["id", "lift_id", "serial_number"]),
    "passes": (
        "v_pass_usage",
        ["customer_id", "usage_type", "access_level", "status"],
        ["id", "customer_id", "valid_until", "remaining"],
    ),
    "cards": ("pass_credentials", ["credential_uid", "status"], ["id", "ski_pass_id", "issued_at"]),
    "events": ("v_events", ["uid", "status", "reason_code"], ["id", "decided_at", "turnstile_id"]),
    "blocks": ("access_blocks", ["reason", "created_by"], ["id", "starts_at", "ends_at"]),
}


def register_reads(resource, table, searchable, fields):
    prefix = "/api/" + resource

    def collection(
        q: str = Query("", max_length=150),
        sort: str = Query("id", description=", ".join(fields)),
        direction: Literal["asc", "desc"] = "asc",
        limit: int = Query(25, ge=1, le=200),
        offset: int = Query(0, ge=0, le=10000000),
    ):
        if sort not in fields:
            raise HTTPException(422, "Допустимые поля сортировки — " + ", ".join(fields))
        # В кластерах с локалью C функция lower не изменяет регистр кириллицы.
        upper = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
        where = " OR ".join(
            f"strpos(translate(lower({f}::text),'{upper}','{upper.lower()}'),%(q)s)>0"
            for f in searchable
        )
        where = "WHERE " + where if q else ""
        order = f"{sort} {direction}" + (", id" if sort != "id" else "")
        with connect() as db:
            items = db.execute(
                f"""SELECT * FROM ski.{table} {where} ORDER BY {order}
                   LIMIT %(n)s OFFSET %(o)s""",
                dict(q=q.lower(), n=limit + 1, o=offset),
            ).fetchall()
            return {"items": items[:limit], "more": len(items) > limit, "offset": offset}

    def detail(item_id: m.Id):
        with connect() as db:
            return result(
                db.execute(f"SELECT * FROM ski.{table} WHERE id=%s", (item_id,)).fetchone()
            )

    app.add_api_route(
        prefix, collection, methods=["GET"], tags=[resource], name="Список " + resource
    )
    app.add_api_route(
        prefix + "/{item_id}", detail, methods=["GET"], tags=[resource], name="Карточка " + resource
    )


def register_writes(resource, create_model, update_model):
    table = CATALOG[resource][0]
    prefix = "/api/" + resource

    def create(data: create_model):
        values = data.model_dump()
        names = ",".join(values)
        placeholders = ",".join(["%s"] * len(values))
        with connect() as db:
            return db.execute(
                f"INSERT INTO ski.{table}({names}) VALUES ({placeholders}) RETURNING *",
                list(values.values()),
            ).fetchone()

    def update(item_id: m.Id, data: update_model):
        values = data.model_dump()
        assignments = ",".join(f"{key}=%s" for key in values)
        with connect() as db:
            return result(
                db.execute(
                    f"UPDATE ski.{table} SET {assignments} WHERE id=%s RETURNING *",
                    [*values.values(), item_id],
                ).fetchone()
            )

    def delete(item_id: m.Id):
        with connect() as db:
            return result(
                db.execute(
                    f"DELETE FROM ski.{table} WHERE id=%s RETURNING id", (item_id,)
                ).fetchone()
            )

    app.add_api_route(
        prefix,
        create,
        methods=["POST"],
        status_code=201,
        tags=[resource],
        name="Создать " + resource,
    )
    app.add_api_route(
        prefix + "/{item_id}", update, methods=["PUT"], tags=[resource], name="Изменить " + resource
    )
    app.add_api_route(
        prefix + "/{item_id}",
        delete,
        methods=["DELETE"],
        tags=[resource],
        name="Удалить " + resource,
    )


for key, metadata in CATALOG.items():
    register_reads(key, *metadata)
register_writes("customers", m.Customer, m.Customer)
register_writes("lifts", m.Lift, m.Lift)
register_writes("gates", m.Gate, m.GateChange)
register_writes("documents", m.Document, m.DocumentChange)


@app.post("/api/import/customers", tags=["customers"])
def batch(csv_text: str = Body(..., media_type="text/csv", max_length=1500000)):
    with connect() as db, db.transaction():
        return import_customers(db, csv_text)


@app.post("/api/passes", tags=["passes"], status_code=201)
def issue(data: m.PassIssue):
    with connect() as db:
        issued = db.execute(
            """SELECT ski.issue_pass(%(customer_id)s,%(uid)s,%(usage_type)s,
            %(usage_limit)s,%(valid_from)s,%(valid_until)s,%(access_level)s,%(benefit_document_id)s) AS pass_id""",
            data.model_dump(),
        ).fetchone()
        return db.execute(
            "SELECT ski_pass_id AS pass_id,id AS card_id FROM ski.pass_credentials WHERE ski_pass_id=%s",
            (issued["pass_id"],),
        ).fetchone()


@app.patch("/api/passes/{item_id}", tags=["passes"])
def change_status(item_id: m.Id, data: m.PassState):
    with connect() as db:
        return result(
            db.execute(
                "UPDATE ski.ski_passes SET status=%s WHERE id=%s RETURNING id,status",
                (data.status, item_id),
            ).fetchone()
        )


@app.delete("/api/passes/{item_id}", tags=["passes"])
def undo_issue(item_id: m.Id):
    """Отмена ошибочной выдачи без событий или блокировок. Для остальных доступна смена статуса."""
    with connect() as db:
        return db.execute("SELECT ski.undo_issue(%s) AS id", (item_id,)).fetchone()


@app.post("/api/passes/{item_id}/replace", tags=["cards"])
def replace(item_id: m.Id, data: m.Reissue):
    with connect() as db:
        return db.execute(
            "SELECT ski.replace_card(%s,%s,%s) AS card_id", (item_id, data.old_uid, data.new_uid)
        ).fetchone()


@app.post("/api/scan", tags=["events"])
def scan(data: m.Swipe):
    """Отправить чтение. Для повтора сетевого запроса сохранить все четыре поля, включая UUID и время."""
    with connect() as db:
        event = db.execute(
            "SELECT ski.check_access(%s,%s,%s,%s) AS id",
            (data.turnstile_id, data.uid, data.device_event_id, data.device_time),
        ).fetchone()
        return db.execute("SELECT * FROM ski.access_events WHERE id=%s", (event["id"],)).fetchone()


@app.post("/api/blocks", tags=["blocks"], status_code=201)
def block(data: m.Block):
    """Укажите ровно одну цель. Конечный срок допускается у запрета для клиента."""
    with connect() as db:
        return db.execute(
            """INSERT INTO ski.access_blocks
            (customer_id,ski_pass_id,credential_id,reason,created_by,ends_at)
            VALUES (%(customer_id)s,%(ski_pass_id)s,%(credential_id)s,%(reason)s,%(created_by)s,%(ends_at)s)
            RETURNING *""",
            data.model_dump(),
        ).fetchone()


@app.post("/api/blocks/{item_id}/close", tags=["blocks"])
def close(item_id: m.Id):
    with connect() as db:
        return result(
            db.execute(
                """UPDATE ski.access_blocks SET ends_at=clock_timestamp()
            WHERE id=%s AND customer_id IS NOT NULL AND (ends_at IS NULL OR ends_at>clock_timestamp())
            RETURNING *""",
                (item_id,),
            ).fetchone()
        )


@app.get("/api/reports", tags=["Отчёты"])
def menu():
    return [{"id": k, "title": v[0]} for k, v in REPORTS.items()]


@app.get("/api/reports/{number}", tags=["Отчёты"])
def report(
    number: int,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=10000000),
    pass_id: m.Id = 1,
    gate_id: m.Id = 1,
    reason: str = Query("VIP_ONLY", max_length=50),
):
    if number not in REPORTS:
        raise HTTPException(404, "Нет такого отчёта")
    with connect() as db:
        rows = fetch_report(db, number, limit + 1, offset, pass_id, gate_id, reason)
    return {"items": rows[:limit], "more": len(rows) > limit, "offset": offset}
