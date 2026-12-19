# Six sets of lights for five orders

A retailer is preparing today's shipments. Five customers ordered the same
string lights. Only six of the ten sets are ready, and the 10:52 customer
has been promised dispatch today. Which orders should the team pack?

## Compare the plans

Each order ships in full or waits. All other items are available. Earlier
orders take priority when two choices fill the same number of orders.

| Order time | Sets needed | Oldest first | Most orders without a promise | Most orders keeping the promise |
| --- | ---: | --- | --- | --- |
| 10:52 | 4 | Ship | Wait | Ship |
| 11:49 | 2 | Ship | Ship | Wait |
| 12:31 | 1 | Wait | Ship | Ship |
| 12:50 | 2 | Wait | Ship | Wait |
| 14:41 | 1 | Wait | Ship | Ship |
| **Orders shipped** | | **2** | **4** | **3** |

The middle plan is useful only if the first order can wait. With the
promise in place, reserve four sets for that order. The remaining two
sets can fill the two single-set orders. The team still needs to follow up
with the 11:49 and 12:50 customers.

## Evidence and assumptions

- **Historical data.** [orders.csv](orders.csv) contains five UK invoices
  dated 1 December 2010 for stock code 22468, a string of ten lights sold
  as one set. Times are the invoice times in the workbook. The last column
  is the value of the whole basket in pence, including other items. It does
  not determine priority.
- **Simulation.** [scenario.json](scenario.json) treats those invoices as
  open orders and adds the available stock, dispatch promise and three
  example plans. The dataset does not establish a shortage or tell us how
  the retailer fulfilled these orders.
- **Before receipt.** The [simulated supplier note](supplier.txt) explores
  an earlier point in the same example. Two sets are on hand and four
  more are expected. The [investigation](../../docs/investigation.md)
  treats the six-set plan as conditional until receipt is verified.
- **At dispatch.** The [simulated warehouse log](receipts.csv) splits
  the four sets into two arrivals. Only two reach the warehouse by
  the simulated 15:00 cutoff. A [conflicting update](supplier-conflict.txt)
  illustrates when to request a check.
  [Run both examples](../../docs/investigation.md#check-warehouse-receipts).
- **Verification.** The offline check compares the extract with its
  recorded SHA-256, applies the oldest-first rule and checks all 32 ways
  of selecting whole orders. It checks both maximum counts and the
  specific orders selected in each example.

## Check the original workbook

The optional source check needs [UCI's original ZIP](https://archive.ics.uci.edu/static/public/352/online+retail.zip)
and openpyxl. Save the ZIP outside the checkout. Run these commands from
the repository root in a Python environment with the indicated dependency.

```sh
python -m pip install openpyxl==3.1.5
python scripts/verify_case.py --archive /path/to/online-retail.zip
```

The verifier first checks the ZIP fingerprint. It then reads the
`Online Retail` worksheet of `Online Retail.xlsx`. Rows 302, 615, 905,
1074 and 2071 contain the selected product. The verifier checks the
invoice numbers, times, product and quantities and sums quantity times
unit price across every line of each selected invoice.

**Source credit.** Chen, D. (2015). [Online Retail](https://doi.org/10.24432/C5BW33).
UCI Machine Learning Repository. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The extract selects one product on one day, omits customer identifiers,
formats invoice times and adds basket totals in pence.
