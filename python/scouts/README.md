# Scouts

Scouts are always-on agents that watch Hacker News for you, built with DBOS durable objects.

Describe what you care about, and a scout checks Hacker News on your schedule, reads the discussions, and writes to you only when something is worth your time.
You can chat with a scout to change what it looks for.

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

- **Scouts schedule themselves.** When a scout starts, it creates a schedule that calls its own `check` method.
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
| `SLACK_WEBHOOK_URL` | A Slack webhook that also receives reports |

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
