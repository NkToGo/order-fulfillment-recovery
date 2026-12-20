# Order Fulfillment Recovery

When a delivery falls short, which orders can still ship today? Compare the
options and see which customer promises each one keeps.

> [!TIP]
> **[Try the interactive walkthrough](walkthrough.html)** · No installation required
>
> Download `walkthrough.html` and open it in a browser with JavaScript enabled.
> On GitHub, use the download button above the file. The walkthrough works
> offline. Try a recount of **3 sets**, then move the partial delivery cutoff
> from **15:00** to **15:20**. Which orders can you add?

The walkthrough uses [five historical invoices](cases/string-lights/README.md)
and simulates the stock, promise, supplier updates and receipts. Your browser
calculates each plan locally. Open **Case notes** for the data source and
recorded AI results. The walkthrough cannot save decisions or reserve stock.

## Try the planner

With Python 3.10 or later, run the example from the repository root.
The planner uses the standard library and runs offline. To use it away
from the checkout, **[install a portable copy](docs/installation.md)**.

```sh
python -m recovery cases/string-lights/orders.csv --available 6 --promise 536398
```

| Plan | Orders shipped | Keeps the 10:52 promise |
| --- | ---: | --- |
| Protect the promise, then fill as many orders as possible | **3** | Yes |
| Oldest first | 2 | Yes |
| Fill the most orders ignoring promises | 4 | No |

The first order takes four sets. With the two remaining sets, the retailer
can ship two single-set orders. The planner names the two orders that wait
and shows how many additional sets each needs.

Change `--available 6` to `--available 3` to see a promise the retailer
cannot keep. The planner flags the shortage and withholds its recommendation.

**[Plan with your own CSV](docs/planner.md)** or
[inspect the five invoices and assumptions](cases/string-lights/README.md).
The invoices come from a UK retailer. The shortage and promise are simulated.

## What if four sets are still on the way?

The same five orders now have only two sets on hand. A
[simulated supplier update](cases/string-lights/supplier.txt) confirms
four more before dispatch. Check how much of the promise depends on
that delivery.

```sh
python -m recovery.investigate cases/string-lights/orders.csv --update cases/string-lights/supplier.txt --on-hand 2 --dispatch 2010-12-01 --promise 536398
```

The first customer needs four sets, so the retailer is **two sets short**
until the delivery arrives. The report quotes the confirmation and shows
the three orders that could ship if all four sets arrive in time.
[See which updates need review](docs/investigation.md).

## What if only two sets arrive in time?

The [simulated warehouse log](cases/string-lights/receipts.csv) records
two sets at 14:50 and another two at 15:20. Check what can ship by 15:00.

```sh
python -m recovery.investigate cases/string-lights/orders.csv --update cases/string-lights/supplier.txt --on-hand 2 --dispatch 2010-12-01 --promise 536398 --receipts cases/string-lights/receipts.csv --cutoff 15:00
```

The two sets already on hand and the two received at 14:50 cover **only
invoice 536398**. The late sets cannot help with this dispatch. Move the
cutoff to `15:20` to see all three orders fit again.
[Check duplicate receipts and conflicting updates](docs/investigation.md#check-warehouse-receipts).

## How well did the planner handle new cases?

The offline rule produced the expected report in **16 of 18 simulated
cases**. It flagged all eight cases that needed review and sent two clear
messages for unnecessary checks. Across the eight plans it returned, the
planner covered 24 orders and all 11 promises. Oldest first covered 18
orders and five promises with the same stock.
[Inspect the cases, both misses and the scoring rules](evaluation/holdout/results.md).

## How did the local agent perform?

The default rule produced the expected report on **8 of 9** simulated
updates. An optional local model tried to finish all nine investigations
before checking customer promises. The host stopped each attempt.
[Inspect the results and replay the recorded actions](evaluation/results.md)
without installing a model.

## Save and reopen a decision

Review the recommendation and type `APPROVE` at the prompt to save it
locally. Press Enter to cancel.

```sh
python -m recovery cases/string-lights/orders.csv --available 6 --promise 536398 --save morning
```

In a new terminal at the same repository root, list decisions and reopen
the allocation even if the CSV has changed.

```sh
python -m recovery --list
python -m recovery --open morning
```

The [decision record](docs/decisions.md) preserves stock, promises,
shipments and waiting orders at approval time. Check current stock before
using an earlier plan.

## What if stock changes during review?

When the count drops from six sets to four, only the promised order
still fits. The planner discards the old approval, shows which orders
now have to wait and asks for a fresh decision. At three sets it reports
the shortage and stops.

[Try the change in two terminals](docs/decisions.md#change-stock-during-review)
using a shared local count. The planner can detect only changes recorded
in the same simulation database.

## What if two coordinators need the same stock?

Saving a plan leaves stock available. To set aside the selected orders'
sets, use `--reserve NAME` on a decision approved against a shared count
and type `RESERVE`. The first reservation reduces the available count.
The second coordinator must review the remaining stock. Repeating the
successful request returns its receipt without taking more sets.

[Try two competing reservations](docs/decisions.md#reserve-simulated-stock)
in a separate local database.

## Scope

Each run covers one scarce product, one warehouse and one dispatch day.
An order ships in full or waits. All reservations are local simulations.
No updates go to a store or customer. The [local agent](docs/investigation.md#optional-local-agent)
is experimental. See the [release roadmap](docs/roadmap.md).

## Verify the example

```sh
python scripts/verify_case.py
python -m unittest discover -s tests -v
```

The first command checks the supplied extract and all 32 ways to select
from five orders. The tests compare the planner with those results and
an exhaustive search over [small orders](docs/planner.md#verification).
When Node.js is available, the tests also run the walkthrough calculations
against the Python planner and delivery checks. CI runs both sets of tests.
[Check the original workbook](cases/string-lights/README.md#check-the-original-workbook)
to reproduce the invoice evidence independently.
