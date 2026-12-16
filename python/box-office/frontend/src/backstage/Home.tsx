import { links } from '../route';

export function Home({ hasEvents }: { hasEvents: boolean }) {
  return (
    <div className="home">
      <h1>
        Sell seats with a <span className="grad">durable object</span>
      </h1>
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
      <p>
        {hasEvents ? 'Pick an event from the list, or create one.' : 'Create an event to start selling.'}{' '}
        To watch its workflows run, buy its tickets in the{' '}
        <a href={links.events} target="_blank">
          box office
        </a>{' '}
        in a second window.
      </p>
      <a className="button primary" href={links.newEvent}>
        New event
      </a>
    </div>
  );
}
