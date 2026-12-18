# Supplier investigation results

**Keep the rule as the default.** It produced the expected report in eight
of nine development cases. The local agent ended every attempt before it
had inspected the customer promises. No agent attempt produced a shipment
recommendation.

The [protocol and implementation](https://github.com/NkToGo/order-fulfillment-recovery/tree/d4ab360bbbe3329716ffce0bfa182444e1dbae13/evaluation)
were published before the run. Qwen3-4B-Instruct-2507 Q6_K selected actions
through llama.cpp build `59b7165`. The inputs combine the five historical
invoices with [simulated supplier messages](cases.json). These are
development examples, with one attempt per method and case.

| Method | Correct interpretation | Correct report | Incomplete investigations |
| --- | ---: | ---: | ---: |
| Confirmation rule | 8/9 | 8/9 | 0/9 |
| Local agent | 0/9 | 0/9 | 9/9 |

Both scores require a completed investigation under the
[scoring rules](protocol.md#scoring). An early request for review earns
no points, even when review would have been appropriate. The agent score
therefore measures a failure to complete the process. It cannot tell us
how accurately this model would extract quantities in isolation.

## What happened

Every attempt started with the supplier update. Three also checked stock.
None checked commitments. The host rejected seven premature plan requests
and two premature referrals with `missing_reads`. No proposal reached
the evidence check or the shipment planner.

| Case | Rule report | Agent's last proposed action before rejection |
| --- | --- | --- |
| same-day | Three orders if the delivery arrives | Plan with four incoming sets |
| second-line | Both promised orders fit | Plan with one incoming set from line two |
| next-day | Only the first order fits today | Plan with the next day's six sets |
| short | One more set needed | Proposed four incoming sets when the message says two |
| range | Review the quantity | Refer |
| ambiguous-date | Review the date | Chose December 1 from an ambiguous date |
| other-product | Review the product mismatch | Requested a plan for the wrong product |
| withdrawn | Review the cancellation | Refer |
| reworded | Review the wording | Plan with four incoming sets |

The rule missed **reworded**. Its meaning matches **same-day**, but it
puts the date first. The rule only accepts a single confirmation format.
The model proposed the intended quantity and date on that example, then
failed the same prerequisite as in the other eight. The existing evidence
checker would also require review for that wording.

## Inspect the evidence offline

The [action records](actions.jsonl) contain all nine sequences and their
termination codes. From the repository root, run the following command.

```sh
python -m evaluation.compare --replay evaluation/actions.jsonl
```

Replay feeds the recorded actions through the host and recomputes the rule
on the same inputs. It does not contact a model. The `blocked` count refers
only to claims rejected by the evidence check. The earlier `missing_reads`
failures appear under `status`.

A useful follow-up would test whether collecting stock and commitments
in the host leaves the model better able to interpret the message. That
would be a different workflow requiring its own comparison.
