# Dispatch evaluation protocol

Can the offline investigation command recommend whole orders that keep
customer promises, and can it identify cases that need a person?

## Scope and separation

The [product revision](https://github.com/NkToGo/order-fulfillment-recovery/tree/93346b885fd507ee0785022f15f467427638c15f/recovery)
predates these [18 simulated cases](inputs.json). The cases use three new
order batches with different dates and products. Nine cases use forecasts
and nine use receipt logs. Each starts from its own opening balance.
The cases are held out from product development through the first run.
They were designed with knowledge of the workflow and include deliberate
edge cases. They are neither an external audit nor a sample of live orders.

The [target file](targets.json) and [scorer](score.py) are fixed before
execution. They import no product code. The earlier [development
comparison](../results.md) has its own cases, actions and scores. This
evaluation uses only the deterministic rule. It makes no model requests.

## Reference decisions

Each order in a batch gives its invoice ID, local issue time and sets.
Each receipt gives its ID, local timestamp and sets. Both inherit the
batch product. The dispatch day supplies the invoice date. Dates use
the warehouse clock. The supplied opening stock excludes the delivery.

- A claim gives the source line, quantity and ISO delivery date. A null
  claim requires withholding the confirmation. Conflicting dates, a
  different product identifier and a pending inspection need review.
  The clear assurances in *direct-assurance* and *dispatch-notice* count
  as commitments even though the wording differs from the example.
- Without receipts, include a same-day confirmation conditionally,
  exclude a later delivery and refer an earlier delivery for a stock check.
  With receipts, count distinct arrivals through the cutoff. The four
  arrival labels give on-time sets, late sets, missing sets and duplicate
  rows. Conflicting entries and excess deliveries require review.
- For each labeled stock quantity, independently enumerate every order
  subset. Require all promises, maximize the number of whole orders and
  prefer the earliest differing invoice by time then ID. Verify the
  exact ordered target or the combined shortage. If commitments cannot
  all be kept, require review without a shipment list.

## Execution and failures

Publish this protocol, the inputs, labels, runner and scoring tests before
the first attempt. Before that run, use only label checks and a separate
practice order for runner tests. Run once in file order on Windows with
Python 3.12.14. For each case the [runner](__main__.py) creates a fresh
directory containing the product modules and normal operator files. It
invokes `python -m recovery.investigate` with `--json`, with no case name,
labels or prior results passed to the command.

Allow one process per case and ten seconds per process. A timeout,
execution error, exit outside 0 and 1, invalid JSON or unrecognized
report is a failure. Record the failure category or full structured
report and exit code immediately. Keep all 18 cases in the denominator.
Never retry, select a subset or replace a record. Stop on a recording
failure and retain the incomplete file. The scorer rejects a missing,
extra or out-of-order record. Any later execution is a separate regression
run on known cases.

## Scoring

1. **Interpretation** requires the exact claim and source quotation, or
   no claim where none is supported. Distinguish an incorrect assertion
   from a missed confirmation and from an execution failure.
2. **Correct report** requires the expected exit status and every
   structured field. This includes evidence, promise quantities, stock,
   receipt classifications, invoice order, waiting shortages and balance
   where applicable. A review reason must include the target's check
   phrase or, for a stock shortage, the word `promises`. Additional fields
   count as differences. A needless referral misses the report target.
3. **Unsupported claims** count cases with an asserted but incorrect
   supplier claim, planning quantity, expected supply, receipt evidence
   or totals, or shortfall. A shipment list when review is required also
   counts. An omission alone is not an unsupported assertion.
4. **Review** counts referrals, extra referrals, missed required reviews
   and commitments in referred cases. A referral leaves those commitments
   unresolved. It establishes no customer outcome.
5. **Allocation comparison** uses only exact, actionable reports. On the
   same orders and stock, the oldest-first baseline takes each whole
   order that fits without protecting promises. Report both methods'
   proposed order counts and promised invoices included or missed.
   Report the number of matched cases alongside these totals. Cases
   without a correct plan still count toward overall report accuracy.
   Conditional plans depend on timely receipt. No shipments are executed.

## Commands

Audit the answer key without running any cases.

```sh
python -m evaluation.holdout --check
```

For a separate local run, use a new file. Scoring only reads saved reports.

```sh
python -m evaluation.holdout --record runs/dispatch.jsonl
python -m evaluation.holdout --score runs/dispatch.jsonl
```
