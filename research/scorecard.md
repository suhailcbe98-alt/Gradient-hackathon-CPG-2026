# Scorecard: ShelfGuard (statement 3)

- Data: `data\out`
- Generated: 2026-12-09 06:03 UTC
- Run: ok, 9 steps
- Statement 3, seed 42
- Cost $0.0000, 0 model calls, 10.3s

**Pass test: PASS**

## Pass test (statement 3)

| Test | Value | Pass |
|---|---|---|
| agreement_ids right (all deductions) | 100.0% (600/600) | PASS |
| planted cases: finding, reason, amount within 1% | 100.0% (120/120) | PASS |
| planted cases within the limit filed automatically | 98.2% (107/109) | PASS |
| valid deductions filed automatically | 0 | PASS |
| citations that do not exist | 0 | PASS |


## All deductions

- coverage 100.0%; finding, reason and amount right on 100.0% (600/600)

| Expected | Right | Got instead |
|---|---|---|
| insufficient_evidence | 100.0% (10/10) | - |
| invalid:below_compliance | 100.0% (20/20) | - |
| invalid:duplicate | 100.0% (20/20) | - |
| invalid:outside_dates | 100.0% (20/20) | - |
| invalid:wrong_stores | 100.0% (20/20) | - |
| no_agreement | 100.0% (15/15) | - |
| partial:over_fee | 100.0% (40/40) | - |
| valid | 100.0% (455/455) | - |

## By trap (the key's tags)

| Trap | Right | Ids right |
|---|---|---|
| amended | 100.0% (22/22) | 100.0% (22/22) |
| duplicate | 100.0% (20/20) | 100.0% (20/20) |
| missing_visits | 100.0% (13/13) | 100.0% (13/13) |
| notes_contradict | 100.0% (6/6) | 100.0% (6/6) |
| two_promotions | 100.0% (8/8) | 100.0% (8/8) |

## Routes

| Route | Deductions |
|---|---|
| analyst | 38 |
| auto_filed | 107 |
| none | 455 |

Filed automatically: INR 9,130,600. Limit: INR 200,000

## Visit notes (optional)

- not produced
