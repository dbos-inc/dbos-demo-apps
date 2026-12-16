import { useState } from 'react';
import { Brand } from '../components/Brand';
import { links, type Route } from '../route';
import { EventList } from './EventList';
import { EventPage } from './EventPage';
import { MyTickets } from './MyTickets';

const CUSTOMER_KEY = 'box-office-customer';
// Number codes that a random name mustn't contain: hate symbols (88, 1488), 1312, and the ones
// people snigger at (69, 420, 8008).
const UNLUCKY = ['88', '1312', '69', '420', '8008'];

function guestNumber(): string {
  for (;;) {
    const number = String(Math.floor(1000 + Math.random() * 9000));
    if (!UNLUCKY.some((code) => number.includes(code))) return number;
  }
}

function initialCustomer() {
  const saved = localStorage.getItem(CUSTOMER_KEY);
  if (saved !== null) return saved;
  const name = `guest-${guestNumber()}`;
  localStorage.setItem(CUSTOMER_KEY, name);
  return name;
}

/** Where buyers find events, choose seats and pay for them */
export function BoxOffice({ route }: { route: Route & { area: 'box-office' } }) {
  const [name, setName] = useState(initialCustomer);
  const customer = name.trim();

  const changeName = (value: string) => {
    setName(value);
    localStorage.setItem(CUSTOMER_KEY, value);
  };

  const navLink = (href: string, text: string, current: boolean) => (
    <a
      href={href}
      className={current ? 'nav-link current' : 'nav-link'}
      aria-current={current ? 'page' : undefined}
    >
      {text}
    </a>
  );

  return (
    <div className="shell">
      <header className="topbar">
        <Brand>Box Office</Brand>
        <nav aria-label="Main">
          {navLink(links.events, 'Events', route.page !== 'tickets')}
          {navLink(links.tickets, 'My tickets', route.page === 'tickets')}
        </nav>
        <label className="who">
          Your name
          <input
            value={name}
            maxLength={40}
            placeholder="Enter your name"
            spellCheck={false}
            onChange={(e) => changeName(e.target.value)}
          />
        </label>
        <a
          className="switch-area"
          href={route.page === 'event' ? links.manage(route.id) : links.backstage}
        >
          Go backstage
        </a>
      </header>
      <main>
        {route.page === 'event' ? (
          <EventPage key={route.id} id={route.id} customer={customer} />
        ) : route.page === 'tickets' ? (
          <MyTickets key={customer} customer={customer} />
        ) : (
          <EventList />
        )}
      </main>
    </div>
  );
}
