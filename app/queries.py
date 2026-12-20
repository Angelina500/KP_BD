from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
# Из файлов читаются только заранее зарегистрированные запросы.
REPORTS = {}
for path in sorted((ROOT / "sql" / "queries").glob("*.sql")):
    raw = path.read_text(encoding="utf-8").strip().rstrip(";")
    code = int(path.name.split("_")[0])
    title = raw.splitlines()[0].removeprefix("-- ")
    query = re.sub(r"(?<!:):([a-z_]+)", r"%(\1)s", raw)
    REPORTS[code] = (title, query)


def fetch_report(db, number, limit=50, offset=0, pass_id=1, gate_id=1, reason="VIP_ONLY"):
    params = dict(pass_id=pass_id, gate_id=gate_id, reason=reason, limit=limit, offset=offset)
    base = REPORTS[number][1]
    sql = "SELECT * FROM (\n" + base + "\n) report LIMIT %(limit)s OFFSET %(offset)s"
    return db.execute(sql, params).fetchall()
