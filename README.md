# Order Fulfillment Recovery

When a delivery falls short, which orders can still ship today? Compare the
options and see which customer promises each one keeps.

> [!TIP]
> **[Try the five-order example](cases/string-lights/README.md)**
> Five orders need ten sets of lights. Six sets are available. The first
> customer has already been promised dispatch today.

## Try the planner

From the repository root, run this command with Python 3.10 or later.
The planner runs offline using the Python standard library.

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

## Scope

Each run covers one scarce product, one warehouse and one dispatch day.
An order ships in full or waits. The planner makes no reservations and
sends no updates. Saved decisions and optional AI investigation are
[planned](docs/roadmap.md).

## Verify the example

```sh
python scripts/verify_case.py
python -m unittest discover -s tests -v
```

The first command checks the supplied extract and all 32 ways to select
from five orders. The tests compare the planner with those results and
an exhaustive search over [small orders](docs/planner.md#verification).
[Check the original workbook](cases/string-lights/README.md#check-the-original-workbook)
to reproduce the invoice evidence independently.
