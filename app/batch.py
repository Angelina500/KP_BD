"""Пакет ограничен 5000 строками. Структурная ошибка отменяет всю загрузку."""

import csv
from io import StringIO
from fastapi import HTTPException
from pydantic import ValidationError
import psycopg
from .models import Customer


def import_customers(db, text):
    reader = csv.DictReader(StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    accepted, errors = [], []
    try:
        if reader.fieldnames != ["full_name", "phone", "birth_date", "email"]:
            raise HTTPException(422, "Ожидался заголовок full_name,phone,birth_date,email")
        for index, row in enumerate(reader, 1):
            if index > 5000:
                raise HTTPException(413, "Допускается не больше 5000 записей")
            try:
                if None in row or None in row.values():
                    raise ValueError("Число полей")
                row["email"] = row["email"] or None
                data = Customer.model_validate(row)
                # Внешняя транзакция уже начата. Вложенная создаёт SAVEPOINT.
                with db.transaction():
                    item = db.execute(
                        """INSERT INTO ski.customers(full_name,phone,birth_date,email)
                         VALUES (%(full_name)s,%(phone)s,%(birth_date)s,%(email)s) RETURNING id""",
                        data.model_dump(),
                    ).fetchone()
                accepted.append({"line": reader.line_num, "id": item["id"]})
            except (ValidationError, ValueError, psycopg.IntegrityError, psycopg.DataError) as err:
                msg = getattr(err, "sqlstate", None) or "FORMAT"
                errors.append({"line": reader.line_num, "code": msg})
    except csv.Error:
        raise HTTPException(422, "Ошибка структуры CSV, все изменения отменены") from None
    return {"accepted": accepted, "errors": errors}
