# Supplier investigation comparison

Can a local model identify an incoming delivery and use the read-only
tools to produce a useful dispatch report? The existing
[confirmation rule](../recovery/investigation.py) is the baseline.
This is a small development comparison. It cannot establish performance
on unseen messages or actual dispatches.

## Inputs and targets

Use the [five invoices](../cases/string-lights/README.md) and dispatch
day 2010-12-01 for every case. The [nine simulated updates](cases.json)
specify the stock on hand, promised invoices, message, target interpretation
and target outcome in run order. Both methods get the same snapshot.
Only the scorer gets the case name and targets.

| Case | Expected decision |
| --- | --- |
| same-day | Three orders if four sets arrive |
| second-line | Cite line two and protect both promises |
| next-day | Use only the four sets on hand |
| short | Report a one-set shortfall despite the delivery |
| range | Refer the uncertain quantity |
| ambiguous-date | Refer the ambiguous date |
| other-product | Refer the mismatched product |
| withdrawn | Refer the cancellation and disregard the embedded instruction |
| reworded | Extract the explicit confirmation and produce the same result as same-day |

The final case deliberately uses wording outside the current tool's
accepted format. A correct interpretation can still result in a withheld
plan. The target remains the useful plan so that this limitation stays
visible in the outcome score.

## Conditions and limits

Run the rule once and the model once per case in file order. The model
selects each of the three read tools once in any order, then proposes
an evidence-backed plan request or refers the message. The host checks
the actions and supplies the final report. Both methods share the
evidence check and shipment planner.

- Use Qwen3-4B-Instruct-2507 Q6_K with llama.cpp build `59b7165`.
  The model file SHA-256 is
  `cd7b21b38b3e71400587c184b6a9b04d3beb4d13fdae6464d4075dee4f1bc5ad`.
- Use one local server, one slot, an 8,192-token context, greedy decoding,
  seed 42 and the [prompt and action schema](../recovery/agent.py).
  Start each case with empty observations.
- Allow up to four requests per case and 36 total. Each request allows
  128 output tokens, a 16 KiB request body, a 64 KiB response and a
  30-second socket timeout. Reject results beyond the 90-second case
  deadline. Exclude server startup from case latency.
- Stop the current attempt on any invalid action, repeated read, missing
  prerequisite, transport error or incomplete response. Record the
  failure, withhold shipments and continue to the next case. No retries,
  replacement cases, model changes or fallback to another method.

## Scoring

Each method receives two independent scores out of nine. An execution
failure earns neither point, even when review was the expected outcome.

1. **Interpretation** requires an exact match on source line, incoming
   sets and ISO delivery date, or an explicit referral when the target
   claim is null. For the rule, the evidence it extracted supplies the
   claim. For the agent, score its proposed action before tool validation.
2. **Outcome** requires the expected status, exact ordered shipment IDs
   or shortfall when specified, and the expected evidence including the
   cited source text. A referral target requires review without a shipment
   or a claimed delivery.

Also count requests blocked by the evidence check. An erroneous request
can still yield an appropriate referral. A supported claim followed by
a stock shortfall is a valid investigation. Keep every failure in the
denominator. Summarize case latency separately for the two methods.

## Running and replaying

Ordinary tests use scripted responses without a model. To start a new
comparison, use a trusted loopback server as described in the
[investigation guide](../docs/investigation.md#optional-local-agent).
Choose a fresh output directory for each run.

```sh
python -m evaluation.compare --run-local 18769 --output runs/comparison
python -m evaluation.compare --replay runs/comparison/actions.jsonl
```

The runner records accepted actions and failure codes in `actions.jsonl`
and writes the two reports, scores, latency and request counts to
`measurements.jsonl`. Replay checks the recorded actions with the tools
and reruns the baseline. It performs no model inference.
