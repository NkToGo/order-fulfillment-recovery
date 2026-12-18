# Plan one dispatch day

Use a snapshot of open orders for one product in one warehouse. Count only
the sets available to these orders. All other items in each order must be
available. Run the planner again if stock or commitments change.

## Prepare a CSV

Use UTF-8 and one row per invoice. For example, save the following as
`orders.csv` outside the checkout.

```csv
invoice,issued,stock_code,sets
A,2026-01-05T09:00,LIGHTS,4
B,2026-01-05T09:15,LIGHTS,2
C,2026-01-05T09:30,LIGHTS,1
```

| Column | Meaning |
| --- | --- |
| `invoice` | Unique text identifier. Leading zeroes matter. |
| `issued` | Warehouse local time in `YYYY-MM-DDTHH:MM` format. |
| `stock_code` | Same product identifier on every row. |
| `sets` | Positive whole number of sets needed to complete this order. |

Headers may appear in any order. Additional columns such as basket value
are ignored. Omit customer details. Use identifiers without leading or
trailing whitespace.

## Compare plans

From the repository root, substitute the path to your CSV and choose how
many sets are available. Repeat `--promise` for every confirmed commitment.
Omit it if there are none.

```sh
python -m recovery /path/to/orders.csv --available 5 --promise A
```

For a shared simulated count, [record stock locally](decisions.md#change-stock-during-review)
and omit `--available`. The planner rechecks that count on approval.

Order A takes four sets and C takes the last one. B waits for two more sets.
Each waiting order's shortage is measured against the stock left after
the plan. These figures apply to each order separately. Adding them up
can count the same leftover stock more than once.

Try promising B as well.

```sh
python -m recovery /path/to/orders.csv --available 5 --promise A --promise B
```

A and B need six sets together. The planner reports one missing set,
lists both commitments and gives no recommendation. The comparisons show
which promises they would miss. A coordinator must resolve the conflict.

To keep a feasible recommendation for later review, see
[Save and reopen a decision](decisions.md). The following statuses apply
to planning without saving.

| Exit status | Meaning |
| ---: | --- |
| 0 | A feasible plan is available. |
| 1 | The promises need more stock than is available. Review required. |
| 2 | Invalid arguments or input. No plan was calculated. |

## How the planner selects orders

1. Sort by invoice time. Break simultaneous ties by invoice identifier in
   ascending text order, regardless of CSV row order.
2. Set aside stock for every promised order. Stop the recommendation if
   they cannot all ship.
3. Use the remaining stock to maximize the number of whole orders.
   When several choices fill the same number, prefer the one that ships
   the earliest invoice where the choices differ.

The [implementation](../recovery/planner.py) first fits the smallest
demands to establish the maximum count. It then considers orders in time
order. An earlier order can replace a later one if removing the largest
remaining selection frees enough stock. This preserves the count while
giving older orders priority. Sorting takes O(n log n) time and the
planner uses O(n) space.

The oldest-first comparison takes each order that fits in turn and skips
those that do not. The other comparison maximizes the count without
reserving stock for promises. Neither comparison authorizes a shipment.

## Verification

The [reference check](../scripts/verify_case.py) enumerates the 32 subsets
of the five historical invoices independently of the planner.
The [planner tests](../tests/test_planner.py) also enumerate all selections
for four orders needing one to four sets each, every combination of
promises and every stock level from zero through total demand. Across
45,056 cases they check the exact selected invoices or the absence of a
feasible plan. These are deterministic rule checks. They do not measure
actual dispatch outcomes.
