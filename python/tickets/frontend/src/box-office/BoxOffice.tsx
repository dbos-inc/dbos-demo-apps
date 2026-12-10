import { useState } from 'react';
import { Brand } from '../components/Brand';
import { links, type Route } from '../route';
import { EventList } from './EventList';
import { EventPage } from './EventPage';
import { MyTickets } from './MyTickets';

const CUSTOMER_KEY = 'box-office-customer';

function initialCustomer() {
  const saved = localStorage.getItem(CUSTOMER_KEY);
  if (saved !== null) return saved;
  const name = `guest-${Math.floor(1000 + Math.random() * 9000)}`;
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
