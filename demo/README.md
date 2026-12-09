# demo/: the ShelfGuard dashboard

```bash
uv run python demo/build_dashboard.py --data-dir data/out
# then open demo/out/shelfguard.html in a browser (no server needed)
```

The script runs `usecase/usecase.yaml` the way the runner does (a dry run: nothing
is filed, outbox writes are only planned) and writes one self-contained page:

- what was deducted, what was not earned, what was filed automatically and what is
  with the analyst, by reason and by retailer;
- the nine pipeline steps with their timings and model calls;
- every deduction with its finding; select one to see why, every citation (the
  agreement or amendment sentence, the earlier claim, the failing store visits) and
  the evidence pack sent to the retailer; presets for the analyst queue (by urgency
  and deadline) and the filed disputes;
- ShelfGuard against typical TPM and deduction tooling;
- the scorecard (`make eval`) and the comparisons (`python -m research.compare`),
  if they have been run.

With `MODEL_PROVIDER` set, the agent and model steps run too and the header shows
the model calls and cost. Nothing here is part of the product: all logic is in
`blocks/`.
