# Scouts

Scouts are always-on agents that watch Hacker News for you, built with DBOS durable objects.

Define a topic to search for, and a scout periodically checks Hacker News, reads discussions, and updates you on relevant new posts.
You can chat with a scout to change what it looks for.

<img width="1894" height="946" alt="A scout's reports on AI agents, with a chat message asking it to skip product launches" src="https://github.com/user-attachments/assets/7b040754-8015-4455-8cec-e5e8be4b7798" />

## How it Works

Because scouts live indefinitely and need to remember what they've found, they're implemented as **durable objects**.
You can think of durable objects like normal programming objects: they have variables (state) and methods. However, in a durable object:

- **State** is keys and values stored in your database. For scouts, this state includes the keywords the scout searches for and the history of stories it found.
- **Methods** are durable workflows, so if a scout is interrupted, it recovers from its last completed step.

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

When you create a new scout, the application calls the `Scout.start` method, initializing a new scout object by setting its search terms, running an initial search, and creating a cron schedule that periodically runs `Scout.find_stories` to perform future searches.
During normal operation, the scout is driven by the cron schedule: every so often it runs `Scout.find_stories` to find new stories and records them for you to view.

Scouts are fully interactive: if you have questions about what the scout is finding, or want to change what's searched for, you can chat with the scout.
Internally, this calls `Scout.on_message`, supplying the scout's state to a chat agent so it can answer your questions and even change the search terms.

To ensure scout state remains consistent if it receives several messages at once, all workflows that edit scout state go through a single "mailbox" queue, which is partitioned on scout ID with concurrency 1. This acts as a per-scout mutual exclusion lock, ensuring at most one method editing a particular scout's state can run at once.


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
