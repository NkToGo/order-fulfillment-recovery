# Order Fulfillment Recovery

When stock runs short, see which orders can ship today without breaking a promise.

> [!TIP]
> [![Try it yourself Interactive Demo](docs/interactive-demo.svg)](https://nktogo.github.io/order-fulfillment-recovery/)
>
> **4 interactive scenarios · No&nbsp;installation · No&nbsp;sign-in**<br>
> Try a stock recount, a late delivery or two conflicting supplier updates.

The demo uses five real invoices from a UK retailer. The shortage, shipping
promise, supplier updates and deliveries are simulated.

[Example orders](cases/string-lights/README.md) · [Build and test](#build-and-test) · [User guide](docs/installation.md)

## What it does

1. **Check the stock.** See what arrived by the shipping cutoff and which
   supplier updates need a closer look.
2. **Compare plans.** See who waits if you ship the oldest orders first.
   The planner finds the most orders you can fill while keeping your promises.
3. **Approve a plan.** Save your decision locally and reopen it later.
   The planner rechecks shared stock counts before approval.

The local planner handles one product at one warehouse for one day.
Each order ships in full or waits. You can simulate reservations without
changing stock in a store.

<picture>
  <source media="(max-width: 640px)" srcset="docs/workflow-phone.svg">
  <img src="docs/workflow.svg" alt="Five customers ordered ten sets of lights. Of the six in stock, four must go to the first customer. Giving both remaining sets to the next customer fills two orders in total. Giving one set each to two later customers fills three and keeps the promise.">
</picture>

## Build and test

Use Python 3.10 or later with SQLite. With Node.js installed, the tests
also check the walkthrough calculations. Run these commands from the repository root.

```sh
python run.py demo
python -m unittest discover -s tests -v
python install.py --zip dist/dispatch.zip
```

The example shows how to ship three orders instead of two with the same six
sets. The tests run offline. The last command builds a portable ZIP.
To try the demo offline, open [walkthrough.html](walkthrough.html) from the extracted folder.

## Documentation

- [Plan with your own orders](docs/planner.md) and [check partial deliveries](docs/investigation.md#check-warehouse-receipts)
- [Save a decision](docs/decisions.md) and [try competing reservations](docs/decisions.md#reserve-simulated-stock)
- [Check the original invoices](cases/string-lights/README.md#check-the-original-workbook) and [verify the recorded results](docs/installation.md#verify-the-recorded-results)
- [Review the 18 dispatch cases](evaluation/holdout/results.md) and [compare the rule with the experimental AI](evaluation/results.md)
- [Scope and limitations](docs/roadmap.md)
