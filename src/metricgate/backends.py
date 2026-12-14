"""Execution backends for verified SQL.

DuckDB ships in-tree. Postgres and BigQuery backends are thin adapters that
import their drivers lazily so the core dependency stays minimal.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

Rows = list[dict[str, Any]]


@runtime_checkable
class Backend(Protocol):
    """Executes a verified SQL string and returns rows as dicts."""

    dialect: str

    def execute(self, sql: str) -> Rows: ...


class DuckDBBackend:
    dialect = "duckdb"

    def __init__(self, database: str = ":memory:") -> None:
        import duckdb

        self._con = duckdb.connect(database)

    def execute(self, sql: str) -> Rows:
        cur = self._con.execute(sql)
        columns = [d[0] for d in cur.description or []]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]

    def close(self) -> None:
        self._con.close()


class PostgresBackend:
    dialect = "postgres"

    def __init__(self, dsn: str, *, conn: Any = None) -> None:
        if conn is not None:
            self._con = conn
            return
        try:
            import psycopg  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "PostgresBackend requires the 'psycopg' extra"
            ) from exc
        self._con = psycopg.connect(dsn)

    def execute(self, sql: str) -> Rows:
        with self._con.cursor() as cur:
            cur.execute(sql)
            columns = [d.name for d in cur.description or []]
            return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]

    def close(self) -> None:
        self._con.close()


class BigQueryBackend:
    dialect = "bigquery"

    def __init__(self, project: str | None = None, *, client: Any = None) -> None:
        if client is not None:
            self._bigquery = None
            self._client = client
            return
        try:
            from google.cloud import bigquery  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "BigQueryBackend requires the 'google-cloud-bigquery' extra"
            ) from exc
        self._bigquery = bigquery
        self._client = bigquery.Client(project=project)

    def estimate_scanned_bytes(self, sql: str) -> int:
        """Dry-run estimate of bytes the query would process."""
        if self._bigquery is not None:
            job_config = self._bigquery.QueryJobConfig(
                dry_run=True, use_query_cache=False
            )
            job = self._client.query(sql, job_config=job_config)
        else:
            # Injected test clients may not model QueryJobConfig; a callable
            # attribute keeps the dry-run path duck-typed.
            job = self._client.query(sql, dry_run=True)
        return int(job.total_bytes_processed)

    def execute(self, sql: str) -> Rows:
        job = self._client.query(sql)
        return [dict(row.items()) for row in job.result()]
