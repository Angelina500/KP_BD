"""Служебные команды для отдельного кластера курсового проекта."""

import argparse
import hashlib
import os
import secrets
from contextlib import contextmanager
from pathlib import Path
import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql"


def admin(name=None, **options):
    return psycopg.connect(
        host=os.environ["PGHOST"],
        port=os.getenv("PGPORT", "5432"),
        dbname=name or os.environ["PGDATABASE"],
        user="postgres",
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5,
        options="-c search_path=ski,pg_catalog -c timezone=Europe/Moscow",
        **options,
    )


def setup(through=999, lab=False):
    name = os.environ["PGDATABASE"]
    if name != "ski_resort" and not (lab and name.startswith("ski_lab_")):
        raise ValueError("Установка разрешена только в БД проекта")
    if len(os.environ["APP_PASSWORD"]) < 16:
        raise ValueError("APP_PASSWORD должен содержать минимум 16 символов")
    with admin() as db:
        if db.execute(
            "SELECT to_regnamespace('ski') IS NOT NULL AND "
            "to_regclass('ski.schema_versions') IS NULL"
        ).fetchone()[0]:
            raise RuntimeError("Уже есть посторонняя схема ski")
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='ski_owner'").fetchone():
            db.execute("CREATE ROLE ski_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE")
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='ski_app'").fetchone():
            db.execute(
                sql.SQL(
                    "CREATE ROLE ski_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOINHERIT PASSWORD {}"
                ).format(sql.Literal(os.environ["APP_PASSWORD"]))
            )
        flags = db.execute("""SELECT count(*) FROM pg_roles r
            WHERE rolname IN ('ski_owner','ski_app') AND NOT rolsuper AND NOT rolcreatedb
            AND NOT rolcreaterole AND NOT rolbypassrls AND NOT rolreplication
            AND rolcanlogin=(rolname='ski_app')
            AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid)""").fetchone()[0]
        if flags != 2:
            raise RuntimeError("Роли не соответствуют изолированному проекту")
        db.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
        db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO ski_app").format(sql.Identifier(name)))
        db.execute(
            sql.SQL("GRANT TEMPORARY ON DATABASE {} TO ski_owner").format(sql.Identifier(name))
        )
        db.execute("CREATE SCHEMA IF NOT EXISTS ski AUTHORIZATION ski_owner")
        db.execute("SET LOCAL ROLE ski_owner")
        db.execute("SET LOCAL search_path TO ski, pg_catalog")
        db.execute("ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC")
        db.execute("""CREATE TABLE IF NOT EXISTS schema_versions (
            version text PRIMARY KEY, digest text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
        for path in sorted((SQL / "migrations").glob("*.sql")):
            if int(path.name.split("_")[0]) > through:
                break
            script = path.read_text(encoding="utf-8")
            digest = hashlib.sha256(script.encode()).hexdigest()
            previous = db.execute(
                "SELECT digest FROM schema_versions WHERE version=%s", (path.name,)
            ).fetchone()
            if previous:
                if previous[0] != digest:
                    raise RuntimeError(f"Изменилась применённая миграция {path.name}")
                continue
            db.execute(script)
            db.execute(
                "INSERT INTO schema_versions(version,digest) VALUES (%s,%s)", (path.name, digest)
            )
            print("Применена", path.name)
        db.execute("RESET ROLE")
        if through >= 6:
            db.execute((SQL / "grants.sql").read_text(encoding="utf-8"))
    if through >= 6:
        from app.db import connect

        with connect() as db:
            db.execute("SELECT 1 FROM ski.lifts LIMIT 1")
    print("Схема готова")


@contextmanager
def laboratory():
    """Каждый запуск создаёт свою БД. Имя удаления не поступает из командной строки."""
    original = os.environ["PGDATABASE"]
    name = "ski_lab_" + secrets.token_hex(8)
    with admin("postgres", autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        os.environ["PGDATABASE"] = name
        try:
            yield
        finally:
            os.environ["PGDATABASE"] = original
            db.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["setup", "test", "bench", "race", "refresh", "demo"])
    parser.add_argument("--rows", type=int, default=120000)
    parser.add_argument("--output", type=Path, default=Path("/tmp/results"))
    args = parser.parse_args()
    if args.action == "setup":
        setup()
    elif args.action == "refresh":
        with admin(autocommit=True) as db:
            db.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY ski.mv_lift_daily")
        print("Сводка обновлена")
    elif args.action == "demo":
        from tools.demo import run

        run()
    elif args.action == "test":
        import pytest

        with laboratory():
            setup(lab=True)
            raise SystemExit(pytest.main(["-v", "-p", "no:cacheprovider", str(ROOT / "tests")]))
    else:
        with laboratory():
            setup(lab=True)
            if args.action == "bench":
                from tools.bench import run

                run(args.rows, args.output)
            else:
                from tools.race import run

                run()


if __name__ == "__main__":
    main()
