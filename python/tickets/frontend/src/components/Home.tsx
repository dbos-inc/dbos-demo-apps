export function Home({ hasEvents, onNew }: { hasEvents: boolean; onNew: () => void }) {
  return (
    <div className="home">
      <h2>Sell seats with a durable object</h2>
      <p>
        Each event's seats are sold by an <strong>Event</strong> durable object. Its methods run
        with three different concurrency scopes:
      </p>
      <ul className="scopes">
        <li>
          <strong>Holds run concurrently.</strong> Row locks in Postgres keep two buyers off the
          same seat.
        </li>
        <li>
          <strong>Checkout and hold expiry run one at a time per hold,</strong> so a hold is never
          bought and released at once.
        </li>
        <li>
          <strong>Open, close and cancel run one at a time per event,</strong> in the event's
          mailbox queue.
        </li>
      </ul>
      <p>{hasEvents ? 'Pick an event from the list, or create one.' : 'Create an event to start selling.'}</p>
      <button className="primary" onClick={onNew}>
        New event
      </button>
    </div>
  );
}
