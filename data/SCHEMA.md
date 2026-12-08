# Data schema: statement <n>, <title>

Agreed by: <team A> and <team B>  |  Date: <date>  |  Version: 1

Both teams on this statement generate data in exactly this layout, so either
team's system runs on the other team's data, and judges can swap them. Change it
only by agreement of both teams, and bump the version.

Conventions (all statements): CSV is UTF-8 with a header row, comma separated;
dates `YYYY-MM-DD`; weeks are the Monday's date; months `YYYY-MM`; lists inside a
cell are `|` separated; an empty cell is null.

## Files

| Path in DATA_DIR | Rows / files | What one row or file is |
|---|---|---|
| `<table>.csv` | ~<n> | <one row = ...> |
| `<folder>/*.md` | ~<n> | <one document = ...> |
| `meta.json` | 1 | statement, seed, as_of_date, params (below) |
| `_key/answer_key.json` | 1 | the truth; never read by the system |

## Tables

### `<table>.csv`

| Column | Type | Binding? | Description |
|---|---|---|---|
| `<id>` | string | binding (statement page) | unique id |
| `<column>` | date | binding (statement page) | |
| `<column>` | enum: see below | agreed extra | |

Binding columns come from the statement page and cannot change. Agreed extra
columns are the ones both teams added.

## Enums

| Name | Values |
|---|---|
| `<status>` | `open`, `closed`, `on_hold` |

## Documents

`<folder>/*.md`: file name is `<id>.md`. Built from the pool in `data/templates/`
(<which templates, how the seed fills them>).

## meta.json params

| Param | Type | Meaning |
|---|---|---|
| `<param>` | int | |

## Answer key

Record types, id fields and expected fields. `results.json` uses the same record
types and id fields, plus the predicted fields and `evidence`.

| Record type | Id fields | Expected fields | In scope |
|---|---|---|---|
| `<cases>` | `case_id` | `<late>` (bool), `<reason>` (enum) | every case, not only positives |

## What is planted

| Pattern | How many per seed | Decoy for it |
|---|---|---|
| <the thing to find> | | <what looks like it but is not> |
