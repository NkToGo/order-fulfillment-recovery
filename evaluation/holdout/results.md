# Dispatch evaluation results

The deterministic workflow returned the expected report in **16 of 18**
simulated cases. It flagged all eight situations that needed human
review. It also sent two clear supplier messages for unnecessary review,
leaving two otherwise feasible shipment lists unavailable.

The [frozen protocol, cases and targets](https://github.com/NkToGo/order-fulfillment-recovery/tree/10716948cf9daca5270cc32ba05007aba6e2846f/evaluation/holdout)
were published before the first run. The [product code](https://github.com/NkToGo/order-fulfillment-recovery/tree/93346b885fd507ee0785022f15f467427638c15f/recovery)
was unchanged from the revision preceding the cases. Each case ran once
through the offline command on Windows with Python 3.12.14. All 18
[recorded responses](observations.jsonl) are included. No model was run.

## What the planner could cover

Ten cases had a feasible plan in the answer key. The command returned
eight plans, all exact matches. On those **eight cases only**, the
oldest-first comparison used the same orders and stock in each case.

| Allocation method | Whole orders covered | Promises included | Promises missed |
| --- | ---: | ---: | ---: |
| Protect promises, then maximize whole orders | 24 | 11 | 0 |
| Oldest first, skipping orders that do not fit | 18 | 5 | 6 |

For example, in *paired-promises* the first order takes six of seven
sets. Oldest first can then fit only one small order, leaving both
promised invoices waiting. Protecting those invoices first uses five
sets and leaves room for two more orders.

Of the 24 proposed orders, 14 used stock counted through a cutoff,
three used opening stock alone and seven depended on a timely delivery.
The ten referrals contained another **12 promises**, all unresolved.
No proposed shipment or referral establishes what a retailer actually
dispatched. Cases reuse three simulated batches, so totals count
orders within scenarios, including repeated invoice IDs across scenarios.

## Interpretation and review

The workflow interpreted 16 supplier messages correctly under the
[scoring rules](protocol.md#scoring), including three cases where it
correctly withheld a claim. It missed two confirmations, made zero
incorrect assertions and produced zero unsupported claims under that
rubric. There were no execution failures or retries.

Both misses involved a firm quantity and date outside the accepted
sentence format. The expected actions below come from the frozen
[targets](targets.json). The command returned no shipment list in either
case.

| Missed message | Expected action |
| --- | --- |
| *direct-assurance* used “We will deliver” | With six incoming sets and two on hand, propose Q, R and S conditionally. |
| *dispatch-notice* started with “Confirmed” | With two on hand and four recorded by cutoff, propose A3, A4, A5 and A6. |

The rule's narrow wording can delay a decision even when a receipt log
is present. A coordinator should verify these messages before relying on
the corresponding stock. The small, deliberately varied set cannot
estimate the frequency of these issues in operational data.

## Case record

| Case | Observed result | Matched target |
| --- | --- | --- |
| paired-promises | Conditional on delivery, A2, A3, A5 and A6 fit | Yes |
| simultaneous-orders | Conditional on delivery, 011, 012 and 013 fit | Yes |
| tomorrow-only | R, T and U fit opening stock | Yes |
| combined-shortage | Review, two sets short | Yes |
| prior-day | Review whether the earlier delivery is already counted | Yes |
| direct-assurance | Review supplier wording | **No** |
| minute-boundary | A1 and A5 fit, excluding the arrival one minute late | Yes |
| overnight-repeat | 012, 013 and 014 fit, ignoring the repeated receipt | Yes |
| ahead-of-estimate | R, S and T fit the early arrival and opening stock | Yes |
| empty-dock | A3, A5 and A6 fit without any receipts | Yes |
| distinct-pallets | 010, 012 and 013 fit with both same-minute receipts | Yes |
| late-balance | Review, three sets short | Yes |
| amended-receipt | Review conflicting quantities for K3 | Yes |
| unexplained-excess | Review five received sets against four confirmed | Yes |
| competing-dates | Review the two different delivery dates | Yes |
| lost-zeroes | Review the product mismatch between 74 and 0074 | Yes |
| inspection-pending | Review the conditional supplier statement | Yes |
| dispatch-notice | Review supplier wording | **No** |

## Verify the record

From the repository root, audit the targets by exhaustive search and
score the saved responses. Neither command runs the product.

```sh
python -m evaluation.holdout --check
python -m evaluation.holdout --score evaluation/holdout/observations.jsonl
```

The scorer lists field differences per case before the totals. The
[inputs](inputs.json) are now public examples. Future runs on them are
regression checks. The [earlier agent comparison](../results.md) used
different inputs and measures a separate workflow.
