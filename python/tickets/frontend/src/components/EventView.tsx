import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, api } from '../api';
import { money, when } from '../format';
import type { EventDetail } from '../types';
import { usePolling } from '../usePolling';
import { EventBadge } from './Badge';
import { HoldPanel } from './HoldPanel';
import { ManageTab } from './ManageTab';
import { SalesBar } from './SalesBar';
import { SeatsTab } from './SeatsTab';

function schedule(event: EventDetail) {
  if (event.status === 'draft') {
    return event.opens_at ? `Sale opens ${when(event.opens_at)}` : 'Sale opens by hand';
  }
  if (event.status === 'on_sale') {
    return event.closes_at ? `Sale closes ${when(event.closes_at)}` : 'Sale closes by hand';
  }
  return null;
}

interface Props {
  id: string;
  customer: string;
  onGone: () => void;
  onChanged: () => void;
}

export function EventView({ id, customer, onGone, onChanged }: Props) {
  const { data: event, error, refresh } = usePolling(() => api.event(id), 1000);
  const [tab, setTab] = useState<'seats' | 'manage'>('seats');
  const [holdSignal, setHoldSignal] = useState(0);

  // Count down by the server's clock, not the browser's
  const serverTime = event?.server_time;
  const offset = useMemo(
    () => (serverTime ? Date.parse(serverTime) - Date.now() : 0),
    [serverTime],
  );

  useEffect(() => {
    if (error instanceof ApiError && error.status === 404) onGone();
  }, [error, onGone]);

  const changed = useCallback(() => {
    refresh();
    onChanged();
  }, [refresh, onChanged]);

  const onHeld = useCallback(() => {
    setHoldSignal((n) => n + 1);
    changed();
  }, [changed]);

  if (!event) return <p className="loading">Loading…</p>;

  const { counts } = event;
  const note = schedule(event);

  return (
    <div className="event-view">
      <section className="event-main">
        <header className="event-head">
          <div>
            <div className="title-line">
              <h2>{event.name}</h2>
              <EventBadge status={event.status} />
            </div>
            <p>
              {event.venue} · {when(event.starts_at)}
            </p>
            <p className="counts">
              {money(event.price_cents)} a seat · {counts.available} available · {counts.held} held ·{' '}
              {counts.sold} sold
              {note && <> · {note}</>}
            </p>
            <SalesBar counts={counts} />
          </div>
          <div className="tabs" role="tablist" aria-label="Event">
            <button
              role="tab"
              aria-selected={tab === 'seats'}
              className={tab === 'seats' ? 'current' : undefined}
              onClick={() => setTab('seats')}
            >
              Seats
            </button>
            <button
              role="tab"
              aria-selected={tab === 'manage'}
              className={tab === 'manage' ? 'current' : undefined}
              onClick={() => setTab('manage')}
            >
              Manage
            </button>
          </div>
        </header>
        <div className="event-body" role="tabpanel">
          {tab === 'seats' ? (
            <SeatsTab event={event} customer={customer} onHeld={onHeld} />
          ) : (
            <ManageTab event={event} onChanged={changed} />
          )}
        </div>
      </section>
      <HoldPanel
        key={customer}
        eventId={event.id}
        customer={customer}
        holdSeconds={event.hold_seconds}
        offset={offset}
        signal={holdSignal}
        onChanged={changed}
      />
    </div>
  );
}
