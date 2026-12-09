# Decision note: rules decide every deduction; fuzzy matching, an agent only for doubtful lines, and a permission hook on every filing

Team: &lt;team name&gt;  |  Vertical: CPG (statement 3)  |  Date: 2026-12-09

## Question

A CPG supplier loses money to retailer deductions taken for promotions that were
never run as agreed. Can we check every deduction against the signed agreement
(and its amendments) and the proof of execution (store visits, rep notes, sales),
and file disputes with no one watching, without ever disputing one that was earned?

## Methods compared

| Decision | Method | How it works | Cost per run |
|---|---|---|---|
| Matching | A: exact | id or promo-code tokens exactly as written | $0 |
| Matching | **B: fuzzy (chosen)** | ids in any spelling, codes with separators, case or a typo, context guard ("aisle A17"), no reference matched by stores and dates; doubtful lines flagged | $0 |
| Matching | C: model / D: hybrid | the model reads the reference against the agreement list (hybrid: only doubtful lines) | pending model access |
| Filing | without / **with permission hook** | hook re-checks finding type, amounts, the limit, that every cited id exists and every quote is in its document | $0 |
| Agent input | without / **with injection guard** | text that reads like an instruction never reaches a model; the line goes to the analyst | $0 |
| Agent answer | **verified by the rules** | the agent's agreements are run through the rules again; only a reproduced finding stands | – |

## Data

Made-up data from `data/generate.py`: 8 retailers, 400 stores, 120 agreements with
52 amendments written in six document styles, 600 deductions, about 8,100 store
visits with rep notes, 96,600 weekly sales rows. Planted per seed: 20 duplicates,
20 outside dates, 20 wrong stores, 20 below compliance, 40 over fee, 15 with no
agreement, 10 with too few visits, each with decoys (an amendment that brings a
period inside, notes that sound negative but are not, exactly half the stores
visited, typo'd codes, another retailer's code). An independent checker in the
generator re-derives every answer. Seeds 42, 3, 7, 11 (and 1–10 for the generator).
Not yet run on another team's data: see What failed.

## Results

`make eval` on seed 42 (research/scorecard.md), offline, 0 model calls, about 9 s:

| Pass test | Needed | Result |
|---|---|---|
| agreement_ids right | ≥ 90% | 100% (600/600) |
| planted cases right (finding, reason, amount within 1%) | ≥ 85% | 100% (120/120) |
| planted cases within the limit filed automatically | ≥ 60% | 98.2% (107/109) |
| valid deductions filed automatically | 0 | 0 |
| citations that do not exist | 0 | 0 |

Seeds 3, 7 and 11: 600/600 right on each.

Matching (research/comparison.md):

| Method | agreement_ids right | Planted right | Valid filed (must be 0) |
|---|---|---|---|
| exact | 96.0–96.7% | 84.2–85.0% | 5, 0, 1 |
| fuzzy | 100% | 100% | 0, 0, 0 |

Permission hook, 30 tampered findings (an invented amendment, a quote not in the
document, an amount above the deduction, a duplicate citing a missing claim, a
compliance failure with no visit, an uncited agreement): **23 filed without the
hook, 0 with it; 0 of 107 good filings refused.**

Injection guard, instruction appended to 30 references (all 12 doubtful lines
among them): **12 injected lines reached a model without the guard, 0 with it**;
all 30 go to the analyst; accuracy unchanged (the rules never read the text).

## Decision

Rules decide every finding, in the statement's binding order, with the evidence
that decides it; fuzzy matching feeds them. Exact matching is cheaper but fails
the pass test (it files valid deductions), so it is out. The agent reviews only
the few doubtful lines, and its answer stands only if the rules reproduce it; the
permission hook guards every filing and the injection guard keeps retailer text
away from the model. We would let the model match references (hybrid) only if, on
other teams' data, fuzzy matching drops below 90% and the hybrid gains more than it
costs; we will measure that as soon as model access works.

## What failed

- Model access: Bedrock returns 403 (the IAM user may not invoke the Claude
  inference profiles) and the Azure deployment returns 404, so the model and hybrid
  columns and the agent with a real model are not measured yet.
- Our first doubt rule flagged 43 lines (every approximate code, every "aisle A17");
  only 12 were really unclear. A doubt the data confirms (the approximate code's
  agreement holds the stores and dates) is now dropped.
- Our tags first tried to predict the key's `tags`; they are trap labels (decoys
  included), so the eval now uses them to slice accuracy by trap instead.
- The injection test found the match step sent injected text to the model even with
  the check step's guard on; the guard now runs in both, and a valid line marked
  for review goes to the analyst instead of being closed.
- Still to do: run on another team's data dir, and a hand-labelled set of 100
  deductions labelled blind by the team.
