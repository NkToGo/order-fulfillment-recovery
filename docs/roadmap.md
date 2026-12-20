# Local release roadmap

An order coordinator needs to decide what to ship after a short delivery.
The first release covers whole orders for one warehouse, one scarce product
at a time and a single dispatch day. Other items are assumed available.
When a promise cannot be met, the coordinator needs to see the conflict
before approving any change.

## 1. Recover one shipment plan

The [local planner](planner.md) compares oldest-first allocation with
plans that maximize whole orders, with and without confirmed promises.
It explains which orders wait and flags impossible commitments.
The [five-order case](../cases/string-lights/README.md) supplies a
reproducible example.

A coordinator can [approve and reopen a decision](decisions.md) locally.
The record preserves the stock and choices shown at review time.

The [read-only investigation tools](investigation.md) inspect a supplier
confirmation, check stock and promises, and request a conditional plan.
A deterministic rule exercises these tools on a single delivery format.

The [first local agent comparison](../evaluation/results.md) recorded
nine incomplete investigations. The rule remains the default. Only the
planner selects orders. Both paths require evidence for quantities and
dates before a shipment proposal can be returned.

**Acceptance.** Reproduce the three reference plans, detect an impossible
promise and reopen an approved decision. Record an actual local agent trial,
including any failures, separately from scripted tests.

## 2. Handle changes and test the limits

The planner [rechecks simulated stock at approval](decisions.md#change-stock-during-review).
If the count changes during review, the coordinator must review the revised
allocation. Recording a decision still leaves the sets available.

An explicit [reservation](decisions.md#reserve-simulated-stock) sets aside
stock for the selected orders. Competing confirmations recheck the balance
and revision. Retrying a successful reservation returns the original receipt.

The [receipt check](investigation.md#check-warehouse-receipts) counts
partial arrivals through the dispatch cutoff and separates late sets
from missing ones. Conflicting evidence requires review. Only a human
can authorize changes to the local simulation.

The [dispatch evaluation](../evaluation/holdout/results.md) recorded
all 18 cases against targets fixed before execution. Sixteen reports
matched. Two clear messages led to unnecessary review.

**Acceptance.** Check plans against exhaustive results on small cases.
Test that stale or repeated approvals cannot oversell stock. Freeze separate
unseen cases and expected outcomes before evaluation. Report kept and
missed commitments, orders filled, incorrect interpretations, unsupported
claims and cases referred to a person.

## 3. Package and demonstrate the workflow

The [portable installation](installation.md) includes the planner, example
inputs and recorded evidence. Coordinators can move the application and
keep their decisions in a separate working folder.

The [interactive walkthrough](../walkthrough.html) compares plans during
a shortage, distinguishes expected sets from counted arrivals and stops
for review when supplier messages disagree. The browser recalculates
allocations from the historical invoices and simulated events. Case notes
identify the source data and the recorded AI results.

**Acceptance.** Verify a fresh installation and the walkthrough at desktop
and phone widths. Reopen a decision and reproduce the published examples
offline without model credentials.

Live store updates, customer messages, payments, split shipments and
transfers between warehouses are outside this release.
