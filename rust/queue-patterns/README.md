# Queue Patterns

This example demonstrates how to use several advanced queue patterns in DBOS.
In particular, it demonstrates **fair queueing**, **rate limits**, and **debouncing**.

## Setup

1. Start Postgres (if you already use Postgres, instead set the `DBOS_SYSTEM_DATABASE_URL` environment variable to your database connection string):

```bash
docker run -d --name queue-patterns-pg -e POSTGRES_PASSWORD=dbos -p 5432:5432 postgres:17
```

2. Start the application, which builds the frontend first, so it needs Node.js as well as Rust:

```shell
# Replace with your URL as needed.
export DBOS_SYSTEM_DATABASE_URL="postgres://postgres:dbos@localhost:5432/dbos_queue_patterns_dbos_sys"
./launch_app.sh
```

Visit http://localhost:8000 to see the queues demo!

## Connecting to DBOS Conductor

To monitor and manage this app from [DBOS Conductor](https://docs.dbos.dev/conductor/overview?language=rust#connecting-to-conductor),
register an application named `dbos-rust-queue-patterns` in the [DBOS Console](https://console.dbos.dev) and
set `DBOS_CONDUCTOR_KEY` to a Conductor API key before starting it:

```bash
export DBOS_CONDUCTOR_KEY=<your API key>
```

The Conductor client lives in the `dbos-enterprise` crate, which must be the same version as `dbos`.
While the app is connected, Conductor recovers its interrupted workflows, rather than the app doing
so when it starts.

## Tests

`cargo test` runs the app in-process against the same Postgres, driving its HTTP routes without
binding a port. Each test drops and recreates a database of its own, named after the app's with
`_test_<name>` appended, so it starts from nothing whatever an earlier run left behind.
