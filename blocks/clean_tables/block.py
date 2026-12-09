"""clean_tables: raw tables into typed, de-duplicated clean tables.

For each table spec it casts every listed column to its type (text, integer,
number, boolean, date or a `|` list), drops rows that miss a required value or
repeat a key, and writes clean.<name>. It all runs inside the store as SQL, so a
table of 100,000 rows takes well under a second. A column the raw table does
not have becomes an empty column, and the report says so: data from another
source can still run.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from contract.block import Block, BlockContext, BlockResult

ColumnType = Literal["text", "integer", "number", "boolean", "date", "list"]
_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")
_TABLE = re.compile(r"^(raw|clean|kpi)\.[a-z_][a-z0-9_]*$")

TRUE_WORDS = ("true", "t", "yes", "y", "1")
FALSE_WORDS = ("false", "f", "no", "n", "0")


class TableSpec(BaseModel):
    """How to clean one table."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(description="raw.<name>")
    target: str = Field(description="clean.<name>")
    columns: dict[str, ColumnType]
    key: list[str] = Field(default_factory=list)
    required: list[str] = Field(default_factory=list)


class CleanTablesInput(BaseModel):
    """No inputs: it reads the raw tables named in its settings."""

    model_config = ConfigDict(extra="forbid")


class TableReport(BaseModel):
    target: str
    source: str
    raw_rows: int
    clean_rows: int
    dropped_missing: int
    dropped_duplicate: int
    missing_columns: list[str]


class CleanTablesOutput(BaseModel):
    tables: list[TableReport]
    summary: str


class CleanTablesSettings(BaseModel):
    tables: list[TableSpec] = Field(default_factory=list)
    skip_missing_tables: bool = False


def _text(column: str) -> str:
    return f"NULLIF(trim(CAST(\"{column}\" AS VARCHAR)), '')"


def cast_sql(column: str, kind: ColumnType, present: bool) -> str:
    """The SQL expression that casts one raw column to its clean type."""
    if not present:
        typed = {
            "text": "VARCHAR",
            "list": "VARCHAR",
            "integer": "BIGINT",
            "number": "DOUBLE",
            "boolean": "BOOLEAN",
            "date": "DATE",
        }[kind]
        return f'CAST(NULL AS {typed}) AS "{column}"'
    raw = _text(column)
    if kind == "text":
        expr = raw
    elif kind == "integer":
        expr = f"TRY_CAST(TRY_CAST(replace({raw}, ',', '') AS DOUBLE) AS BIGINT)"
    elif kind == "number":
        expr = f"TRY_CAST(replace({raw}, ',', '') AS DOUBLE)"
    elif kind == "boolean":
        yes = ", ".join(f"'{w}'" for w in TRUE_WORDS)
        no = ", ".join(f"'{w}'" for w in FALSE_WORDS)
        expr = (
            f"CASE WHEN lower({raw}) IN ({yes}) THEN TRUE "
            f"WHEN lower({raw}) IN ({no}) THEN FALSE ELSE NULL END"
        )
    elif kind == "date":
        expr = f"TRY_CAST({raw} AS DATE)"
    else:  # list: trim each item, drop empty items
        expr = (
            f"NULLIF(array_to_string(list_filter(list_transform("
            f"string_split({raw}, '|'), lambda x: trim(x)), lambda x: x <> ''), '|'), '')"
        )
    return f'{expr} AS "{column}"'


class CleanTables(Block[CleanTablesInput, CleanTablesOutput]):
    name = "clean_tables"
    input_model = CleanTablesInput
    output_model = CleanTablesOutput
    settings_model = CleanTablesSettings

    def run(
        self, inputs: CleanTablesInput, ctx: BlockContext
    ) -> BlockResult[CleanTablesOutput]:
        settings = CleanTablesSettings.model_validate(ctx.settings)
        existing = set(ctx.store.tables())
        reports: list[TableReport] = []
        for spec in settings.tables:
            self._check_names(spec)
            if spec.source not in existing:
                if settings.skip_missing_tables:
                    ctx.decide(spec.source, "skipped", "table not in the data dir")
                    continue
                raise ValueError(
                    f"{spec.source} is not loaded; tables: {sorted(existing)}"
                )
            reports.append(self._clean(spec, ctx))
        summary = "; ".join(
            f"{r.target} {r.clean_rows}/{r.raw_rows}"
            + (
                f" (missing {', '.join(r.missing_columns)})"
                if r.missing_columns
                else ""
            )
            for r in reports
        )
        ctx.note(f"cleaned {len(reports)} tables: {summary}")
        return ctx.result(CleanTablesOutput(tables=reports, summary=summary))

    @staticmethod
    def _check_names(spec: TableSpec) -> None:
        if not (_TABLE.match(spec.source) and spec.source.startswith("raw.")):
            raise ValueError(f"source must be raw.<name>, not {spec.source!r}")
        if not (_TABLE.match(spec.target) and spec.target.startswith("clean.")):
            raise ValueError(f"target must be clean.<name>, not {spec.target!r}")
        for column in [*spec.columns, *spec.key, *spec.required]:
            if not _NAME.match(column):
                raise ValueError(f"bad column name {column!r}")
        for column in [*spec.key, *spec.required]:
            if column not in spec.columns:
                raise ValueError(f"{column!r} is a key or required but not a column")

    @staticmethod
    def _count(ctx: BlockContext, sql: str) -> int:
        rows = ctx.store.query(f"SELECT count(*) AS n FROM ({sql})")
        return int(rows[0]["n"]) if rows else 0

    def _clean(self, spec: TableSpec, ctx: BlockContext) -> TableReport:
        described = ctx.store.query(f"DESCRIBE {spec.source}")
        raw_columns = {str(r["column_name"]) for r in described}
        missing = [c for c in spec.columns if c not in raw_columns]
        for column in missing:
            ctx.decide(
                f"{spec.source}.{column}", "filled empty", "column not in raw table"
            )
        selects = ", ".join(
            cast_sql(c, kind, c not in missing) for c, kind in spec.columns.items()
        )
        typed = f"SELECT {selects} FROM {spec.source}"
        where = " AND ".join(f'"{c}" IS NOT NULL' for c in spec.required) or "TRUE"
        kept = f"SELECT * FROM ({typed}) WHERE {where}"
        final = kept
        if spec.key:
            keys = ", ".join(f'"{c}"' for c in spec.key)
            final = (
                f"SELECT * FROM ({kept}) "
                f"QUALIFY row_number() OVER (PARTITION BY {keys} ORDER BY {keys}) = 1"
            )
        raw_rows = self._count(ctx, f"SELECT * FROM {spec.source}")
        kept_rows = self._count(ctx, kept)
        clean_rows = ctx.store.write_query(spec.target, final)
        report = TableReport(
            target=spec.target,
            source=spec.source,
            raw_rows=raw_rows,
            clean_rows=clean_rows,
            dropped_missing=raw_rows - kept_rows,
            dropped_duplicate=kept_rows - clean_rows,
            missing_columns=missing,
        )
        if report.dropped_missing or report.dropped_duplicate:
            ctx.decide(
                spec.target,
                "dropped rows",
                f"{report.dropped_missing} missing a required value, "
                f"{report.dropped_duplicate} repeated a key",
            )
        return report
