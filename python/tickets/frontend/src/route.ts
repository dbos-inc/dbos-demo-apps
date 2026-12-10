import { useEffect, useState } from 'react';

/** The app has two areas: the box office, for buyers, and backstage, for organizers */
export type Route =
  | { area: 'box-office'; page: 'events' }
  | { area: 'box-office'; page: 'tickets' }
  | { area: 'box-office'; page: 'event'; id: string }
  | { area: 'backstage'; page: 'home' }
  | { area: 'backstage'; page: 'new' }
  | { area: 'backstage'; page: 'event'; id: string };

// The page is in the URL, so reloading keeps it, and each area can have a window of its own

export const links = {
  events: '#',
  tickets: '#tickets',
  event: (id: string) => `#event/${encodeURIComponent(id)}`,
  backstage: '#backstage',
  newEvent: '#backstage/new',
  manage: (id: string) => `#backstage/event/${encodeURIComponent(id)}`,
};

function routeFromUrl(): Route {
  const parts = location.hash.slice(1).split('/');
  if (parts[0] === 'backstage') {
    if (parts[1] === 'new') return { area: 'backstage', page: 'new' };
    if (parts[1] === 'event' && parts[2]) {
      return { area: 'backstage', page: 'event', id: decodeURIComponent(parts[2]) };
    }
    return { area: 'backstage', page: 'home' };
  }
  if (parts[0] === 'tickets') return { area: 'box-office', page: 'tickets' };
  if (parts[0] === 'event' && parts[1]) {
    return { area: 'box-office', page: 'event', id: decodeURIComponent(parts[1]) };
  }
  return { area: 'box-office', page: 'events' };
}

export function useRoute() {
  const [route, setRoute] = useState(routeFromUrl);
  useEffect(() => {
    const onChange = () => setRoute(routeFromUrl());
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return route;
}
