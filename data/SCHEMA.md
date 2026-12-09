# Data schema: statement 3, CPG: dispute promotion deductions that were not earned

Agreed by: <our team> and <other statement-3 team>  |  Date: <date>  |  Version: 1 (proposed)

Both teams on this statement generate data in exactly this layout, so either
team's system runs on the other team's data, and judges can swap them. Change it
only by agreement of both teams, and bump the version.

Conventions (all statements): CSV is UTF-8 with a header row, comma separated;
dates `YYYY-MM-DD`; weeks are the Monday's date; months `YYYY-MM`; lists inside a
cell are `|` separated; booleans `true` / `false`; an empty cell is null. Money is INR.

## Files

| Path in DATA_DIR | Rows / files | What one row or file is |
|---|---|---|
| `retailers.csv` | 8 | a retailer |
| `stores.csv` | 400 | a store of one retailer |
| `products.csv` | 150 | a product of the brand |
| `agreements/<agreement_id>.md` | 120 | one signed promotion agreement (text) |
| `agreements/<agreement_id>_amend_<n>.md` | any | amendment n to that agreement (text) |
| `deductions.csv` | 600 | one deduction line taken from a brand invoice |
| `visits.csv` | >= 3,000 | one field visit to a store |
| `sales_weekly.csv` | store x product x week | units sold and price in one week |
| `meta.json` | 1 | statement, seed, as_of_date, params (below) |
| `_key/answer_key.json` | 1 | the truth; never read by the system |

## Tables

All columns below are binding (statement page). No agreed extras yet.

### `retailers.csv`
| Column | Type | Description |
|---|---|---|
| `retailer_id` | string | unique id |
| `name` | string | retailer name as agreements write it |

### `stores.csv`
| Column | Type | Description |
|---|---|---|
| `store_id` | string | unique id |
| `retailer_id` | string | owner |
| `region` | string | |
| `cluster` | string | unique across retailers; a cluster belongs to one retailer |

### `products.csv`
| Column | Type | Description |
|---|---|---|
| `product_id` | string | unique id |
| `brand` | string | |
| `category` | string | |
| `list_price` | number | INR |

### `deductions.csv`
| Column | Type | Description |
|---|---|---|
| `deduction_id` | string | unique, zero-padded (text order = number order) |
| `retailer_id` | string | |
| `invoice_id` | string | the invoice it was taken from |
| `date` | date | when the retailer took the deduction |
| `period_start` | date | 1st of a calendar month |
| `period_end` | date | last day of the same month |
| `amount` | number | INR |
| `stores_cited` | list of store ids | pipe separated |
| `reference_text` | string | messy free text; may name agreement ids or promo codes in any spelling; >= 30% name no promo code |

### `visits.csv`
| Column | Type | Description |
|---|---|---|
| `visit_id` | string | unique id |
| `store_id` | string | |
| `date` | date | |
| `display_present` | boolean or empty | |
| `shelf_share_pct` | number 0-100 or empty | |
| `promo_price_seen` | boolean or empty | |
| `out_of_stock` | boolean or empty | |
| `rep_notes` | string or empty | free text |

### `sales_weekly.csv`
| Column | Type | Description |
|---|---|---|
| `week` | date | the Monday |
| `store_id` | string | |
| `product_id` | string | |
| `units` | integer | |
| `price` | number | INR |

Key for citations: `week|store_id|product_id`.

## Enums

| Name | Values |
|---|---|
| mechanic | `display`, `shelf_placement`, `price_cut` |
| finding | `valid`, `invalid`, `partial`, `no_agreement`, `insufficient_evidence` |
| reason | `below_compliance`, `outside_dates`, `wrong_stores`, `duplicate`, `over_fee`, `` (empty) |
| route | `auto_filed`, `analyst`, `none` |
| tags | `duplicate`, `two_promotions`, `missing_visits`, `notes_contradict`, `amended` |

## Documents

`agreements/<agreement_id>.md` states, in prose, a table or a list: the retailer
(by name, optionally with its id), the stores (a list of store ids, or one cluster
name meaning all its stores), the products, the mechanic, start and end dates
(1st of a month, last day of a month), the monthly fee in INR, the compliance
threshold %, the agreed shelf share % (shelf_placement only) and the promo code.

`agreements/<agreement_id>_amend_<n>.md` states only the terms it changes (dates,
or only the start or end date; stores as a full replacement list or a cluster;
fee; threshold). It applies to every period. Where several amendments change the
same term, the highest n wins.

To agree with the other team (open):
- date formats used in documents (ours: `1 March 2026`, `March 1, 2026`,
  `2026-03-01`, `1st March 2026`, `01-Mar-2026`; never numeric day/month);
- fee formats (ours: `INR 1,25,000`, `Rs. 1,25,000/-`, `₹1,25,000`, `INR 125000`,
  `Rs. 1.25 lakh`);
- whether an amendment may add or remove stores instead of replacing the list.

## meta.json params

| Param | Type | Meaning |
|---|---|---|
| `auto_file_limit_inr` | int | 200000: automatic filing only at or below this disputable amount |
| `currency` | string | `INR` (agreed extra) |

## Answer key

| Record type | Id fields | Expected fields | In scope |
|---|---|---|---|
| `deductions` | `deduction_id` | `agreement_ids` (list), `finding`, `reason`, `disputable_amount`, `tags` (list) | all 600 |
| `visit_notes` (ours, optional) | `visit_id` | `contradicts_checkbox` (bool) | every visit with a note |

`results.json` records of type `deductions` carry `deduction_id`,
`agreement_ids`, `finding`, `reason`, `disputable_amount`, `route`, `evidence`.

## What is planted

| Pattern | How many per seed | Decoy for it |
|---|---|---|
| duplicate | 20 | same agreement, different month; two promotions vs one of them |
| outside_dates | 20 (some only after an amendment) | a period only an amendment brought inside |
| wrong_stores | 20 (some only after an amendment) | a store an amendment added |
| below_compliance | 20 (some only through rep notes, or a raised threshold) | notes that sound negative but are not ("No issues, end-cap fully set up") |
| over_fee (partial) | 40 (some only after a fee cut) | a claim above the old fee after a fee rise |
| no_agreement | 15 (another retailer's code, an unknown id or code, or no reference) | references with typos in a real code |
| insufficient_evidence | 10 | exactly half the stores visited (enough) |
