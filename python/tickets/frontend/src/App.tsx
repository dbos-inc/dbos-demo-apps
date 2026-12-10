import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { EventBadge } from './components/Badge';
import { EventView } from './components/EventView';
import { Home } from './components/Home';
import { NewEvent } from './components/NewEvent';
import { SalesBar } from './components/SalesBar';
import { TicketsView } from './components/TicketsView';
import { day } from './format';
import { usePolling } from './usePolling';

type Route = { page: 'home' } | { page: 'new' } | { page: 'tickets' } | { page: 'event'; id: string };

// The page is in the URL, so reloading keeps it
function routeFromUrl(): Route {
  const hash = location.hash.slice(1);
  if (hash === 'new') return { page: 'new' };
  if (hash === 'tickets') return { page: 'tickets' };
  if (hash.startsWith('event/')) return { page: 'event', id: decodeURIComponent(hash.slice(6)) };
  return { page: 'home' };
}

function hashFor(route: Route) {
  return route.page === 'event' ? `event/${encodeURIComponent(route.id)}` : route.page === 'home' ? '' : route.page;
}

const CUSTOMER_KEY = 'box-office-customer';

function initialCustomer() {
  const saved = localStorage.getItem(CUSTOMER_KEY);
  if (saved !== null) return saved;
  const name = `guest-${Math.floor(1000 + Math.random() * 9000)}`;
  localStorage.setItem(CUSTOMER_KEY, name);
  return name;
}

function App() {
  const [route, setRoute] = useState(routeFromUrl);
  const [lastEvent, setLastEvent] = useState<string | null>(null);
  const [name, setName] = useState(initialCustomer);
  const customer = name.trim();
  const { data: events, error, refresh } = usePolling(api.events, 3000);

  useEffect(() => {
    const onChange = () => setRoute(routeFromUrl());
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);

  useEffect(() => {
    if (route.page === 'event') setLastEvent(route.id);
  }, [route]);

  const go = useCallback(
    (to: Route) => {
      location.hash = hashFor(to);
      setRoute(to);
      refresh();
    },
    [refresh],
  );

  const onGone = useCallback(() => go({ page: 'home' }), [go]);

  const changeName = (value: string) => {
    setName(value);
    localStorage.setItem(CUSTOMER_KEY, value);
  };

  const selected = route.page === 'event' ? route.id : null;
  const onEvents = route.page !== 'tickets';

  return (
    <div className="shell">
      <header className="topbar">
        <h1>Box Office</h1>
        <nav aria-label="Main">
          <button
            className={onEvents ? 'nav-link current' : 'nav-link'}
            aria-current={onEvents ? 'page' : undefined}
            onClick={() => go(lastEvent ? { page: 'event', id: lastEvent } : { page: 'home' })}
          >
            Events
          </button>
          <button
            className={route.page === 'tickets' ? 'nav-link current' : 'nav-link'}
            aria-current={route.page === 'tickets' ? 'page' : undefined}
            onClick={() => go({ page: 'tickets' })}
          >
            My tickets
          </button>
        </nav>
        <label className="who">
          You are:
          <input
            value={name}
            maxLength={40}
            placeholder="Your name"
            spellCheck={false}
            onChange={(e) => changeName(e.target.value)}
          />
        </label>
      </header>
      <div className="app">
        <nav className="sidebar" aria-label="Events">
          <button
            className={route.page === 'new' ? 'primary current' : 'primary'}
            onClick={() => go({ page: 'new' })}
          >
            New event
          </button>
          <ul>
            {events?.map((e) => (
              <li key={e.id}>
                <button
                  className={e.id === selected ? 'event-link current' : 'event-link'}
                  aria-current={e.id === selected ? 'page' : undefined}
                  onClick={() => go({ page: 'event', id: e.id })}
                >
                  <span className="event-link-top">
                    <span className="event-name">{e.name}</span>
                    <EventBadge status={e.status} />
                  </span>
                  <span className="event-date">{day(e.starts_at)}</span>
                  <SalesBar counts={e.counts} />
                </button>
              </li>
            ))}
          </ul>
          {events?.length === 0 && <p className="empty">No events yet.</p>}
        </nav>
        <main>
          {error !== null && (
            <p className="banner" role="alert">
              Can't reach the server. Retrying…
            </p>
          )}
          {route.page === 'event' ? (
            <EventView
              key={route.id}
              id={route.id}
              customer={customer}
              onGone={onGone}
              onChanged={refresh}
            />
          ) : route.page === 'new' ? (
            <NewEvent onCreated={(id) => go({ page: 'event', id })} />
          ) : route.page === 'tickets' ? (
            <TicketsView
              key={customer}
              customer={customer}
              onOpenEvent={(id) => go({ page: 'event', id })}
            />
          ) : (
            <Home hasEvents={(events?.length ?? 0) > 0} onNew={() => go({ page: 'new' })} />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
