# Order Fulfillment Recovery

When a delivery falls short, which orders can still ship today? Compare the
options and see which customer promises each one keeps.

> [!TIP]
> **[Try the five-order example](cases/string-lights/README.md)**
> Five orders need ten sets of lights. Six sets are available. The first
> customer has already been promised dispatch today.

## What changes when you protect a promise?

Shipping the oldest orders first fills **two orders**. Sending the four
smaller orders instead would break the promise. Shipping the first order
and two single-set orders keeps the promise and fills **three orders**.

The [invoice data](cases/string-lights/orders.csv) comes from a UK retailer.
The stock shortage and promise are simulated. The example and its offline
checks are available now. The planner, saved decisions and optional AI
investigation are [planned](docs/roadmap.md).

## Verify the example

From a checkout with Python 3.10 or later, run the following commands.
The offline checks use the Python standard library.

```sh
python scripts/verify_case.py
python -m unittest discover -s tests -v
```

The first command checks the supplied extract and all three proposed plans.
[Check the original workbook](cases/string-lights/README.md#check-the-original-workbook)
to reproduce the invoice evidence independently.
