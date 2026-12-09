"""compute_promo_kpis: the KPI layer for promotion proof (compliance and sales).

Per agreement, store and month it counts the visits to the agreement's stores,
how many show the agreed mechanic and how many found the product out of stock.
A store complies in a month when more than half its visits show the mechanic
and no more than half are out of stock (exactly half is not more than half).
Showing the mechanic: display_present for display, shelf_share_pct at or above
the agreed share for shelf_placement, promo_price_seen for price_cut; an empty
value does not show it. A note flag (classify_visit_notes) turns a true
checkbox false for display and price cut, never the reverse, and shelf share is
never overridden. compliance_rate = complying stores / visited stores.

Sales: units of the agreement's products in its stores per week, as promo
weeks or the baseline weeks before the start, and the lift per month.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field

from contract.block import Block, BlockContext, BlockResult

_TABLE = re.compile(r"^(raw|clean|kpi)\.[a-z_][a-z0-9_]*$")


class PromoKpisInput(BaseModel):
    """No inputs: it reads the clean tables named in settings."""

    model_config = ConfigDict(extra="forbid")


class PromoKpisOutput(BaseModel):
    store_months: int
    agreement_months: int
    sales_weeks: int
    lift_months: int
    used_note_flags: bool
    summary: str


class PromoKpisSettings(BaseModel):
    visits_table: str = "clean.visits"
    notes_table: str = "clean.visit_notes"
    agreements_table: str = "clean.agreements"
    agreement_stores_table: str = "clean.agreement_stores"
    agreement_products_table: str = "clean.agreement_products"
    sales_table: str = "clean.sales_weekly"
    baseline_weeks: int = Field(default=4, ge=1)


def _t(name: str) -> str:
    if not _TABLE.match(name):
        raise ValueError(f"bad table name {name!r}")
    return name


class ComputePromoKpis(Block[PromoKpisInput, PromoKpisOutput]):
    name = "compute_promo_kpis"
    input_model = PromoKpisInput
    output_model = PromoKpisOutput
    settings_model = PromoKpisSettings

    def run(
        self, inputs: PromoKpisInput, ctx: BlockContext
    ) -> BlockResult[PromoKpisOutput]:
        s = PromoKpisSettings.model_validate(ctx.settings)
        tables = set(ctx.store.tables())
        with_notes = _t(s.notes_table) in tables
        if not with_notes:
            ctx.decide(
                s.notes_table,
                "no note flags",
                "table missing: checkboxes stand as ticked",
            )
        notes_join = (
            f"LEFT JOIN {s.notes_table} n ON n.visit_id = v.visit_id"
            if with_notes
            else ""
        )
        display_absent = (
            "coalesce(TRY_CAST(n.display_absent AS BOOLEAN), false)"
            if with_notes
            else "false"
        )
        price_absent = (
            "coalesce(TRY_CAST(n.price_absent AS BOOLEAN), false)"
            if with_notes
            else "false"
        )
        # Every column is cast here, so a table whose types were guessed still works.
        visits = f"""
            SELECT v.visit_id, v.store_id, CAST(v.date AS DATE) AS date,
                   strftime(CAST(v.date AS DATE), '%Y-%m') AS month,
                   TRY_CAST(v.display_present AS BOOLEAN) AS display_present,
                   TRY_CAST(v.shelf_share_pct AS DOUBLE) AS shelf_share_pct,
                   TRY_CAST(v.promo_price_seen AS BOOLEAN) AS promo_price_seen,
                   coalesce(TRY_CAST(v.out_of_stock AS BOOLEAN), false) AS oos,
                   {display_absent} AS display_absent, {price_absent} AS price_absent
            FROM {_t(s.visits_table)} v {notes_join}
            WHERE v.date IS NOT NULL"""
        shows = """CASE a.mechanic
                WHEN 'display' THEN coalesce(v.display_present, false) AND NOT v.display_absent
                WHEN 'price_cut' THEN coalesce(v.promo_price_seen, false) AND NOT v.price_absent
                WHEN 'shelf_placement' THEN v.shelf_share_pct IS NOT NULL
                     AND TRY_CAST(a.agreed_share_pct AS DOUBLE) IS NOT NULL
                     AND v.shelf_share_pct >= TRY_CAST(a.agreed_share_pct AS DOUBLE)
                ELSE false END"""
        store_months = ctx.store.write_query(
            "kpi.store_month_compliance",
            f"""
            WITH v AS ({visits}),
            av AS (
                SELECT s.agreement_id, v.*, {shows} AS shows
                FROM v
                JOIN {_t(s.agreement_stores_table)} s ON s.store_id = v.store_id
                JOIN {_t(s.agreements_table)} a ON a.agreement_id = s.agreement_id
            )
            SELECT agreement_id, month, store_id,
                   count(*) AS visits,
                   sum(CAST(shows AS INTEGER)) AS visits_showing,
                   sum(CAST(oos AS INTEGER)) AS visits_oos,
                   sum(CAST(shows AS INTEGER)) * 2 > count(*)
                       AND sum(CAST(oos AS INTEGER)) * 2 <= count(*) AS complies,
                   string_agg(visit_id, '|' ORDER BY date, visit_id) AS visit_ids,
                   string_agg(CASE WHEN NOT shows OR oos THEN visit_id END, '|'
                              ORDER BY date, visit_id) AS failing_visit_ids
            FROM av GROUP BY agreement_id, month, store_id""",
        )
        agreement_months = ctx.store.write_query(
            "kpi.agreement_month_compliance",
            f"""
            WITH n AS (SELECT agreement_id, count(*) AS stores_total
                       FROM {s.agreement_stores_table} GROUP BY agreement_id)
            SELECT c.agreement_id, c.month, n.stores_total,
                   count(*) AS stores_visited,
                   sum(CAST(c.complies AS INTEGER)) AS stores_complying,
                   sum(CAST(c.complies AS INTEGER)) / count(*) AS compliance_rate,
                   sum(c.visits) AS visits,
                   string_agg(CASE WHEN NOT c.complies THEN c.store_id END, '|'
                              ORDER BY c.store_id) AS failing_stores
            FROM kpi.store_month_compliance c JOIN n USING (agreement_id)
            GROUP BY c.agreement_id, c.month, n.stores_total""",
        )
        sales_weeks = lift_months = 0
        if {_t(s.sales_table), _t(s.agreement_products_table)} <= tables:
            sales_weeks = ctx.store.write_query(
                "kpi.promo_weekly_sales",
                f"""
                SELECT a.agreement_id, w.week,
                       CASE WHEN w.week >= a.start_date THEN 'promo' ELSE 'baseline' END AS phase,
                       sum(w.units) AS units, sum(w.units * w.price) AS revenue
                FROM {s.agreements_table} a
                JOIN {s.agreement_stores_table} st ON st.agreement_id = a.agreement_id
                JOIN {s.agreement_products_table} p ON p.agreement_id = a.agreement_id
                JOIN {s.sales_table} w ON w.store_id = st.store_id AND w.product_id = p.product_id
                WHERE a.start_date IS NOT NULL AND a.end_date IS NOT NULL
                  AND w.week >= a.start_date - INTERVAL {int(s.baseline_weeks * 7)} DAY
                  AND w.week <= a.end_date
                GROUP BY a.agreement_id, w.week, phase""",
            )
            lift_months = ctx.store.write_query(
                "kpi.promo_month_lift",
                """
                WITH base AS (SELECT agreement_id, avg(units) AS baseline_units
                              FROM kpi.promo_weekly_sales WHERE phase = 'baseline'
                              GROUP BY agreement_id)
                SELECT w.agreement_id, strftime(w.week, '%Y-%m') AS month,
                       avg(w.units) AS weekly_units, b.baseline_units,
                       CASE WHEN b.baseline_units > 0
                            THEN round(100 * (avg(w.units) / b.baseline_units - 1), 1) END
                            AS lift_pct
                FROM kpi.promo_weekly_sales w JOIN base b USING (agreement_id)
                WHERE w.phase = 'promo'
                GROUP BY w.agreement_id, month, b.baseline_units""",
            )
        else:
            ctx.decide("sales", "skipped", "no sales or agreement products table")
        summary = (
            f"{store_months} store-months and {agreement_months} agreement-months of "
            f"compliance; {sales_weeks} promo sales weeks, {lift_months} months of lift"
        )
        ctx.note(summary)
        return ctx.result(
            PromoKpisOutput(
                store_months=store_months,
                agreement_months=agreement_months,
                sales_weeks=sales_weeks,
                lift_months=lift_months,
                used_note_flags=with_notes,
                summary=summary,
            )
        )
