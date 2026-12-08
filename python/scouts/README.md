# Scouts

Scouts are always-on agents that watch Hacker News for you, built with DBOS durable objects.

Define a topic to search for, and a scout checks Hacker News on your schedule, reads discussions, and updates you on relevant new posts and comments.
You can chat with a scout to change what it looks for.

<img width="1894" height="946" alt="A scout's reports on AI agents, with a chat message asking it to skip product launches" src="https://github.com/user-attachments/assets/7b040754-8015-4455-8cec-e5e8be4b7798" />

## How it Works

Because scouts run forever, they're implemented as **durable objects**.
You can think of durable objects like normal programming objects: they have variables (state) and methods. However, in a durable object:

- **State** is keys and values stored in Postgres. For scouts, this state includes the keywords the scout searches for and the history of stories it found.
- **Methods** are durable workflows.

Here's the interface (methods) of the scout object:

```python
@DBOS.durable_object("Scout")
class Scout(DurableObject):

    @DBOS.workflow()
    def start(self, interest: str, schedule: Schedule, now: datetime) -> None:
        """Set up a new scout and begin finding stories."""

    @DBOS.workflow()
    def find_stories(
        self, scheduled_at: datetime, context: Any
    ) -> Optional[dict[str, int]]:
        """Look for new stories and report them. Runs on the scout's schedule."""

    @DBOS.workflow()
    def on_message(self, text: str, now: datetime) -> None:
        """Reply to the user and update the brief if they ask."""

    @DBOS.workflow()
    def edit(self, brief: Brief, schedule: Schedule) -> None:
        """Change the brief or the schedule."""

    @DBOS.workflow()
    def delete(self) -> None:
        """Stop everything this scout does and forget everything it knows."""
```

When you create a new scout, the application calls the `Scout.start` method, initializing a new scout object by setting its search terms, running an initial search, and creating a schedule for future searches.


## Setup

You need [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/), and an [OpenAI API key](https://platform.openai.com/api-keys).

1. Set your OpenAI API key:

```bash
export OPENAI_API_KEY='your-api-key-here'
```

2. Launch the backend and frontend:

```bash
./launch_app.sh
```

The app is available at http://localhost:5173/.

## How It Works

Each scout is a **durable object**, defined in `scout.py`.
Its state is stored in your database and its methods are durable workflows, so it keeps its schedule and memory through crashes and restarts.

- **Scouts schedule themselves.** When a scout starts, it creates a schedule that calls its own `find_stories` method.
- **Scouts do one thing at a time.** Every method that changes a scout's state goes through a mailbox: a queue partitioned by scout, with a concurrency of one per partition. Simultaneous messages can't overwrite each other.
- **Checks don't hold up chat.** Checks are slow, so they run on a separate queue, only read state, and send what they find to the mailbox.
- **Scouts never repeat a story.** A report and the list of stories it covers are saved in one transaction.

## Options

Set these environment variables before launching:

| Variable | Purpose |
|---|---|
| `DBOS_SYSTEM_DATABASE_URL` | A Postgres database to use instead of SQLite |
| `DBOS_CONDUCTOR_KEY` | Connects the app to [DBOS Conductor](https://docs.dbos.dev/production/conductor) |
| `OPENAI_MODEL` | The OpenAI model to use (default `gpt-6-luna`) |

The app has no sign-in and only accepts connections from your computer.

## Tests

Run the tests, which use SQLite unless you set `DBOS_TEST_DATABASE_URL` (its DBOS tables are erased):

```bash
uv run pytest
```

Measure how well scouts find and pick stories, using your OpenAI key:

```bash
uv run python -m evals.run
```
