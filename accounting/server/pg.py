"""PostgreSQL 兼容层：连接、占位符、SQLite 方言转换、行访问。"""

from __future__ import annotations

import re
from typing import Any, Iterable

CONFLICT_TARGETS = {
    "app_meta": ["key"],
    "entity": ["id"],
    "app_user": ["id"],
    "user_entity": ["user_id", "entity_id"],
    "exposure": ["id"],
    "instrument": ["id"],
    "hedge_relation": ["id"],
    "valuation": ["id"],
    "effectiveness_test": ["id"],
    "journal_entry": ["id"],
    "journal_line": ["id"],
    "reserve_ledger": ["id"],
    "amortization_schedule": ["id"],
    "disclosure_item": ["id"],
    "approval": ["id"],
    "audit_log": ["id"],
    "market_data": ["kind", "key"],
    "gl_balance": ["id"],
    "period_close": ["period"],
    "alert": ["id"],
    "task_run": ["id"],
    "bundle_link": ["relation_id"],
    "import_batch": ["id"],
    "attachment": ["id"],
    "gl_posting_batch": ["id"],
}

_INSERT_REPLACE = re.compile(
    r"INSERT\s+OR\s+REPLACE\s+INTO\s+(\w+)\s*\(([^)]*)\)\s*VALUES\s*(\([^)]*\))",
    re.IGNORECASE | re.DOTALL,
)
_PRAGMA_TABLE = re.compile(r"PRAGMA\s+table_info\s*\(\s*(\w+)\s*\)", re.IGNORECASE)
_INSERT_IGNORE = re.compile(
    r"INSERT\s+OR\s+IGNORE\s+INTO\s+(\w+)\s*\(([^)]*)\)\s*VALUES\s*(\([^)]*\))",
    re.IGNORECASE | re.DOTALL,
)


def _replace_insert_or_replace(sql: str) -> str:
    def repl(match: re.Match) -> str:
        table = match.group(1)
        columns = [c.strip() for c in match.group(2).split(",") if c.strip()]
        target = CONFLICT_TARGETS.get(table)
        values = match.group(3)
        head = f"INSERT INTO {table} ({', '.join(columns)}) VALUES {values}"
        if not target:
            return head
        updates = [f"{c} = EXCLUDED.{c}" for c in columns if c not in target]
        action = f"DO UPDATE SET {', '.join(updates)}" if updates else "DO NOTHING"
        return f"{head} ON CONFLICT ({', '.join(target)}) {action}"

    return _INSERT_REPLACE.sub(repl, sql)


def _placeholders(sql: str) -> str:
    out: list[str] = []
    quote = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            if quote and i + 1 < len(sql) and sql[i + 1] == "'":
                out.append("''")
                i += 2
                continue
            quote = not quote
            out.append(ch)
        elif ch == "?" and not quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def translate(sql: str) -> str:
    sql = re.sub(
        r"datetime\('now'\)",
        "to_char(now(), 'YYYY-MM-DD HH24:MI:SS')",
        sql,
        flags=re.IGNORECASE,
    )
    sql = _replace_insert_or_replace(sql)

    def ignore_repl(match: re.Match) -> str:
        return f"INSERT INTO {match.group(1)} ({match.group(2)}) VALUES {match.group(3)} ON CONFLICT DO NOTHING"

    sql = _INSERT_IGNORE.sub(ignore_repl, sql)
    return _placeholders(sql)


class Row:
    def __init__(self, values: tuple, columns: list[str]):
        self._values = values
        self._index = {name: i for i, name in enumerate(columns)}

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._values[self._index[key]]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def keys(self):
        return list(self._index)

    def get(self, key, default=None):
        return self._values[self._index[key]] if key in self._index else default


class Result:
    def __init__(self, cursor=None, rows: Iterable[tuple] | None = None, columns: list[str] | None = None):
        self._cursor = cursor
        self._rows = list(rows) if rows is not None else None
        self._columns = columns or []

    def fetchone(self):
        if self._rows is not None:
            return Row(self._rows.pop(0), self._columns) if self._rows else None
        row = self._cursor.fetchone()
        if row is None:
            return None
        columns = [d.name for d in self._cursor.description]
        return Row(tuple(row), columns)

    def fetchall(self):
        if self._rows is not None:
            rows, self._rows = self._rows, []
            return [Row(r, self._columns) for r in rows]
        rows = self._cursor.fetchall()
        columns = [d.name for d in self._cursor.description]
        return [Row(tuple(r), columns) for r in rows]

    def __iter__(self):
        return iter(self.fetchall())


class PgConnection:
    is_postgres = True

    def __init__(self, dsn: str):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("使用 PostgreSQL 需要安装 psycopg：pip install 'psycopg[binary]'") from exc
        self.raw = psycopg.connect(dsn)

    def execute(self, sql: str, params: tuple = ()):
        pragma = _PRAGMA_TABLE.match(sql.strip())
        if pragma:
            table = pragma.group(1)
            rows = self.raw.execute(
                """SELECT ordinal_position - 1, column_name, data_type, is_nullable, ''
                   FROM information_schema.columns
                   WHERE table_name = %s ORDER BY ordinal_position""",
                (table,),
            ).fetchall()
            return Result(rows=rows, columns=["cid", "name", "type", "notnull", "dflt"])
        if sql.strip().upper().startswith("PRAGMA"):
            return Result(rows=[], columns=[])

        query = translate(sql)
        cursor = self.raw.cursor()
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        return Result(cursor)

    def executemany(self, sql: str, seq):
        cursor = self.raw.cursor()
        cursor.executemany(translate(sql), list(seq))
        return Result(cursor)

    def executescript(self, script: str):
        for statement in script.split(";"):
            statement = statement.strip()
            if not statement:
                continue
            self.raw.cursor().execute(statement)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()
