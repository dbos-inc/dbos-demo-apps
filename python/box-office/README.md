# Box Office

An event box office built with DBOS durable objects.

Create an event with a seating plan, open its sale, and let buyers hold seats and check out.
Holds expire if they aren't paid for in time, and their seats go to the first customers on the waitlist. Cancel the event, and every sale is refunded.
An event can also hold a presale draw, whose winners get to buy before everyone else.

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
    def enter_draw(self, customer: str) -> dict[str, Any]:
        """Enter the presale draw."""

    @DBOS.workflow()
    def end_presale(self) -> None:
        """Let everyone buy, not only the winners of the presale draw."""

    @DBOS.workflow()
    def close_sale(self) -> None: ...

    @DBOS.workflow()
    def cancel(self) -> int:
        """Stop the sale and refund every ticket."""

    @DBOS.workflow()
    def join_waitlist(self, customer: str, count: int) -> dict[str, Any]:
        """Wait in line for up to this many seats."""

    @DBOS.workflow()
    def leave_waitlist(self, customer: str) -> None: ...

    @DBOS.workflow()
    def offer_seats(self) -> None:
        """Hold the seats that have come back for the customers at the front of the line."""

    @DBOS.workflow()
    def send_alerts(self) -> None:
        """Alert the organizer to each sales milestone that has been reached, once."""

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

### State outside the object, and inside it

An event has two kinds of state.

Its seats, holds, payments and tickets are **outside the object**, in the box office's own tables.
The rest of the app reads them with plain SQL: the seat map, a customer's tickets, the sales report.
The object's methods are the only code that changes those rows, and they do it in datasource transactions, declared on the object's methods like any other function:

```python
@ds.transaction(isolation_level="READ COMMITTED")
def _take_seats(self, hold_id, customer, seats, count): ...
```

Its waitlist, its presale draw and the sales alerts it has sent are **inside the object**, in `self.state`, a key-value store that DBOS keeps for each object.
Nothing else in the app needs them, so they don't need tables, a schema or any SQL:

```python
def waitlist(self) -> list[dict[str, Any]]:
    return self.state.get("waitlist", default=[])
```

The two kinds of state never commit in the same transaction, so nothing that must always agree is split between them.
When seats come back, `offer_seats` takes them for the first customer in line (outside), then takes that customer off the waitlist (inside).
If the app crashes between the two, the workflow recovers, finds that it has already taken the seats, and finishes the job.

### The presale draw

Until the sale opens, customers can enter the draw.
Many may enter at once, so their entries don't wait in the mailbox. If each one were added to a list, two customers entering together could overwrite each other, so each entry is a key of its own:

```python
self.state.set(ENTRANT + customer, True)
```

`open_sale` picks the winners, in a step, and then puts the event on sale.
DBOS records a step's result, so if the app crashes before the sale opens, it opens with the same winners.
A delayed `end_presale` workflow lets everyone else buy when the presale is over.

### Sales alerts

The organizer gets an alert when an event is 50% sold, 90% sold, and sold out.
Two sales can reach a milestone at once, so `send_alerts` runs in the mailbox, and keeps the alerts it has sent in `self.state`. Each is sent once.
The alert itself stands in for an email: it's a line in the app's log. The event's page backstage lists those sent.

### Each method runs with the concurrency it needs

A classic actor handles one message at a time.
A popular event can't: thousands of buyers want seats the moment the sale opens.
So the Event's methods don't all run the same way:

| Method | Runs | Why |
|---|---|---|
| `hold` | Concurrently, called directly | Row locks in Postgres keep two buyers off the same seat. `FOR UPDATE SKIP LOCKED` lets buyers who ask for "best available" pass each other by. |
| `checkout`, `release`, `expire` | One at a time per hold, on a queue partitioned by hold ID | A hold can't expire while its card is being charged, and a second click on "Pay" gets the first one's outcome. |
| `enter_draw` | Concurrently, called directly | Each entry has a key of its own. |
| `create`, `open_sale`, `end_presale`, `close_sale`, `cancel`, `join_waitlist`, `leave_waitlist`, `offer_seats`, `send_alerts` | One at a time per event, on a queue partitioned by event ID: the event's mailbox | Changes to the sale never overlap, and nor do changes to the waitlist or the draw. |

Because holds and checkouts don't wait in the mailbox, the mailbox alone can't keep them away from a cancellation.
The database does: taking seats and issuing tickets each read the event's row `FOR SHARE`, and `cancel`'s `UPDATE` of that row waits for them.
A checkout already charging a card when the event is cancelled sees the cancellation when it comes to issue tickets, and has its own charge refunded.

### When the payment provider fails

A checkout is given a token for the customer's card, not its number, because DBOS stores a workflow's arguments in its database.
Charges and refunds are steps that retry, with an idempotency key, so a retry never charges twice.
If a charge keeps failing, its checkout puts the seats back on sale and enqueues a `void` workflow, in case the card was charged all the same.
If a refund keeps failing, the cancellation that asked for it fails too, and **Retry refunds** backstage runs the cancellation again for the payments that are left.

### Timers commit with the data

A hold's expiry is a delayed `expire` workflow.
It is enqueued in the same transaction that takes the seats, with DBOS's `dbos.enqueue_workflow` SQL function, so there is never a hold without an expiry, nor an expiry for a hold that was refused.
An event's scheduled opening and closing are enqueued the same way, in the transaction that creates it.
This works because the box office's tables are in the same Postgres database as DBOS's system tables.

The event's page backstage lists the event's workflows that haven't finished, with `DBOS.list_workflows(object_name="Event", object_id=...)`: expiries waiting to fire, checkouts charging cards, refunds after a cancellation.
A bought hold's expiry stays there until its time comes, and then finds nothing to do.

## Setup

You need [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/), and Postgres.
The app uses `postgresql+psycopg://postgres:dbos@localhost:5432/box_office` unless you set `DBOS_DATABASE_URL`, and creates the database if it doesn't exist.
To start Postgres in Docker:

```bash
docker run -d --name box-office-db -e POSTGRES_PASSWORD=dbos -p 5432:5432 postgres:16
```

Build the frontend:

```bash
(cd frontend && npm ci && npm run build)
```

Then start the app:

```bash
uv run python main.py
```

The app has two areas:

- The **box office**, at http://localhost:8000/, is where buyers find events, choose seats and pay. One of its test cards is always declined.
- **Backstage**, at http://localhost:8000/#backstage, is where organizers create events and run their sales, and where you can see each event's workflows.

Create an event backstage and open its sale. Then open the box office in a second window beside it, and watch the workflows as you buy tickets.
To compete for seats, open another box office window and change the name at the top.

To see the waitlist, click **Send in a crowd** backstage. Simulated buyers take every seat that's left, which takes about ten seconds.
Then join the waitlist in the box office. Some of the crowd change their minds or never pay, so within a minute seats come back and are reserved for you.

To see the presale draw, create an event whose sale opens **At a time**, and tick **Hold a presale draw**.
Enter the draw in the box office, and click **Send in a crowd** backstage for some competition.
**Open sale** picks the winners, without waiting for the time. Then **Send in a crowd** has the crowd's winners buy.

To see DBOS recover, click **Crash this app** backstage while workflows are running, such as when a crowd is buying.
Then start it again with `uv run python main.py`: the checkouts that were interrupted finish, and no card is charged twice.
The crowd isn't made of workflows, so it doesn't come back.

[API.md](API.md) describes the backend's HTTP API.

To work on the frontend, run `npm run dev` in `frontend` while the app is running. It serves the frontend at http://localhost:5173/, and updates it as you edit.

## Load test

`loadtest.py` sends a crowd of buyers at one event, then checks the tables for oversold seats, lost holds and double charges:

```bash
uv run python main.py &
uv run python loadtest.py
```

## Tests

The tests need Postgres:

```bash
export DBOS_TEST_DATABASE_URL=postgresql+psycopg://postgres:dbos@localhost:5432/box_office_test
uv run pytest
```
