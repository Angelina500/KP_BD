"""Соединение API. Контекст with фиксирует успешный запрос или отменяет его целиком."""

import os
import psycopg
from psycopg.rows import dict_row


def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"],
        port=os.getenv("PGPORT", "5432"),
        dbname=os.environ["PGDATABASE"],
        user="ski_app",
        password=os.environ["APP_PASSWORD"],
        connect_timeout=5,
        row_factory=dict_row,
        options="-c search_path=pg_catalog,ski -c timezone=Europe/Moscow "
        "-c lock_timeout=2500 -c statement_timeout=15000",
    )
