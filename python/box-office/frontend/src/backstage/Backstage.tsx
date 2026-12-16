import { api } from '../api';
import { Brand } from '../components/Brand';
import { EventBadge } from '../components/Badge';
import { Offline } from '../components/Offline';
import { SalesBar } from '../components/SalesBar';
import { day } from '../format';
import { links, type Route } from '../route';
import { usePolling } from '../usePolling';
import { CrashButton } from './CrashButton';
import { Home } from './Home';
import { ManageEvent } from './ManageEvent';
import { NewEvent } from './NewEvent';

/** Where organizers create events and run their sales, and where to see what DBOS is doing */
export function Backstage({ route }: { route: Route & { area: 'backstage' } }) {
  const { data: events, error, refresh } = usePolling(api.events, 3000);
  const selected = route.page === 'event' ? route.id : null;

  return (
    <div className="shell backstage">
      <header className="topbar">
        <Brand>
          <a href={links.backstage}>Backstage</a>
        </Brand>
        <CrashButton onRecovered={refresh} />
        <a className="switch-area" href={selected ? links.event(selected) : links.events}>
          Go to the box office
        </a>
      </header>
      <div className="app">
        <nav className="sidebar" aria-label="Events">
          <a className="button primary" href={links.newEvent}>
            New event
          </a>
          <ul>
            {events?.map((e) => (
              <li key={e.id}>
                <a
                  className={e.id === selected ? 'event-link current' : 'event-link'}
                  aria-current={e.id === selected ? 'page' : undefined}
                  href={links.manage(e.id)}
                >
                  <span className="event-link-top">
                    <span className="event-name">{e.name}</span>
                    <EventBadge status={e.status} />
                  </span>
                  <span className="event-date">{day(e.starts_at)}</span>
                  <SalesBar counts={e.counts} />
                </a>
              </li>
            ))}
          </ul>
          {events?.length === 0 && <p className="empty">No events yet.</p>}
        </nav>
        <main>
          <Offline error={error} />
          {route.page === 'event' ? (
            <ManageEvent key={route.id} id={route.id} onChanged={refresh} />
          ) : route.page === 'new' ? (
            <NewEvent
              onCreated={(id) => {
                refresh();
                location.hash = links.manage(id);
              }}
            />
          ) : (
            <Home hasEvents={(events?.length ?? 0) > 0} />
          )}
        </main>
      </div>
    </div>
  );
}
