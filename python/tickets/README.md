# Box Office

An event box office built with DBOS durable objects.

Create an event with a seating plan, open its sale, and let buyers hold seats and check out.
Holds expire if they aren't paid for in time. Cancel the event, and every sale is refunded.

## How it Works

Each event is a **durable object**, addressed by the event's ID.
Its methods are durable workflows, so a checkout interrupted halfway through recovers from its last completed step, and never charges a card twice.

```python
@DBOS.durable_object("Event")
class Event(DurableObject):

    @DBOS.workflow()
    def create(self, spec: dict[str, Any]) -> None:
        """Set up the event and its seats, and schedule its sale."""

    @DBOS.workflow()
    def open_sale(self) -> None: ...

    @DBOS.workflow()
    def close_sale(self) -> None: ...

    @DBOS.workflow()
    def cancel(self) -> int:
        """Stop the sale and refund every ticket."""

    @DBOS.workflow()
    def hold(self, customer: str, seats: Optional[list[str]], count: Optional[int]) -> dict[str, Any]:
        """Hold seats for a customer: these seats, or this many of the best available."""

    @DBOS.workflow()
    def checkout(self, hold_id: str, card_token: str) -> str:
        """Charge for a hold and issue its tickets."""

    @DBOS.workflow()
    def release(self, hold_id: str) -> str:
        """Give back a hold, unless it has been checked out."""

    @DBOS.workflow()
    def expire(self, hold_id: str) -> str:
        """End a hold whose time is up, unless it has been checked out."""

    @DBOS.workflow()
    def refund(self, payment_id: str) -> None: ...

    @DBOS.workflow()
    def void(self, payment_id: str) -> None:
        """Refund whatever was charged by a checkout that issued no tickets."""
```

### The event's state is the app's own tables

An event's state isn't kept in the durable object's key-value store.
It is the event's rows in the box office's tables (`events`, `seats`, `holds`, `payments`, `tickets`), which the rest of the app reads with plain SQL: the seat map, a customer's tickets, the sales report.
The object's methods are the only code that changes those rows, and they do it in datasource transactions, declared on the object's methods like any other function:

```python
@ds.transaction(isolation_level="READ COMMITTED")
def _take_seats(self, hold_id, customer, seats, count): ...
```

### Each method runs with the concurrency it needs

A classic actor handles one message at a time.
A popular event can't: thousands of buyers want seats the moment the sale opens.
So the Event's methods don't all run the same way:

| Method | Runs | Why |
|---|---|---|
| `hold` | Concurrently, called directly | Row locks in Postgres keep two buyers off the same seat. `FOR UPDATE SKIP LOCKED` lets buyers who ask for "best available" pass each other by. |
| `checkout`, `release`, `expire` | One at a time per hold, on a queue partitioned by hold ID | A hold can't expire while its card is being charged, and a second click on "Pay" gets the first one's outcome. |
| `create`, `open_sale`, `close_sale`, `cancel` | One at a time per event, on a queue partitioned by event ID: the event's mailbox | Lifecycle changes never overlap. |

Because holds and checkouts don't wait in the mailbox, the mailbox alone can't keep them away from a cancellation.
The database does: taking seats and issuing tickets each read the event's row `FOR SHARE`, and `cancel`'s `UPDATE` of that row waits for them.
A checkout already charging a card when the event is cancelled sees the cancellation when it comes to issue tickets, and has its own charge refunded.

### When the payment provider fails

A checkout is given a token for the customer's card, not its number, because DBOS stores a workflow's arguments in its database.
Charges and refunds are steps that retry, with an idempotency key, so a retry never charges twice.
If a charge keeps failing, its checkout puts the seats back on sale and enqueues a `void` workflow, in case the card was charged all the same.
If a refund keeps failing, the cancellation that asked for it fails too, and **Retry refunds** on the Manage tab runs the cancellation again for the payments that are left.

### Timers commit with the data

A hold's expiry is a delayed `expire` workflow.
It is enqueued in the same transaction that takes the seats, with DBOS's `dbos.enqueue_workflow` SQL function, so there is never a hold without an expiry, nor an expiry for a hold that was refused.
An event's scheduled opening and closing are enqueued the same way, in the transaction that creates it.
This works because the box office's tables are in the same Postgres database as DBOS's system tables.

The event's **Manage** tab lists the event's workflows that haven't finished, with `DBOS.list_workflows(object_name="Event", object_id=...)`: expiries waiting to fire, checkouts charging cards, refunds after a cancellation.
A bought hold's expiry stays there until its time comes, and then finds nothing to do.

## Setup

You need [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/), and Postgres.
The app uses `postgresql+psycopg://postgres:dbos@localhost:5432/tickets` unless you set `DBOS_DATABASE_URL`, and creates the database if it doesn't exist.
To start Postgres in Docker:

```bash
docker run -d --name tickets-db -e POSTGRES_PASSWORD=dbos -p 5432:5432 postgres:16
```

Then launch the backend and frontend:

```bash
./launch_app.sh
```

The app is available at http://localhost:5173/.
Type a name at the top to buy as that customer; open a second browser window with another name to compete for seats.
The card `4000 0000 0000 0002` is declined; any other card number is charged.

[API.md](API.md) describes the backend's HTTP API.

## The mailbox, compared

Holds can also be sent through the event's mailbox, one at a time, as a classic actor would handle them: tick "Wait in the event's mailbox" before holding seats, or pass `"via": "mailbox"` to the API.

`loadtest.py` sends a crowd of buyers at one event, and when the event is sold out, checks the tables for oversold seats, lost holds and double charges:

```bash
uv run python main.py &
uv run python loadtest.py --holds-only                # holds called directly
uv run python loadtest.py --holds-only --via mailbox  # holds wait in the mailbox
```

With 100 buyers, on a laptop, holds called directly were granted about three times as fast as holds that waited in the mailbox (about 20 a second against 7), and each one waited a third as long (a median of 2.8 seconds against 8.4).
The mailbox's queue polls every 20 ms, and the requests waiting on it check for their results as often, so little of that difference is time spent between polls.
Called directly, the single Python process is what limits the rate, not Postgres; uncontended, a hold takes about 45 ms.

## Tests

The tests need Postgres:

```bash
export DBOS_TEST_DATABASE_URL=postgresql+psycopg://postgres:dbos@localhost:5432/tickets_test
uv run pytest
```
