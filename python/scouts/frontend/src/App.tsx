import { useEffect, useState } from 'react';
import { api } from './api';
import { NewScout } from './components/NewScout';
import { ScoutView } from './components/ScoutView';
import { usePolling } from './usePolling';

// The selected scout is in the URL, so reloading the page keeps it
const selectedFromUrl = () => location.hash.slice(1) || null;

function App() {
  const [selected, setSelected] = useState(selectedFromUrl);
  const { data: scouts, error, refresh } = usePolling(api.list, 3000);

  useEffect(() => {
    const onChange = () => setSelected(selectedFromUrl());
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);

  const select = (id: string | null) => {
    location.hash = id ?? '';
    setSelected(id);
    refresh();
  };

  return (
    <div className="app">
      <nav className="sidebar" aria-label="Scouts">
        <h1>Scouts</h1>
        <button className={selected ? 'primary' : 'primary current'} onClick={() => select(null)}>
          New scout
        </button>
        <ul>
          {scouts?.map((s) => (
            <li key={s.id}>
              <button
                className={s.id === selected ? 'scout-link current' : 'scout-link'}
                aria-current={s.id === selected ? 'page' : undefined}
                onClick={() => select(s.id)}
              >
                <span>{s.name}</span>
                {s.unread > 0 && s.id !== selected && <span className="unread">{s.unread} new</span>}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <main>
        {error !== null && (
          <p className="banner" role="alert">
            Can't reach the server. Retrying…
          </p>
        )}
        {selected ? (
          <ScoutView key={selected} id={selected} onGone={() => select(null)} />
        ) : (
          <NewScout onCreated={select} />
        )}
      </main>
    </div>
  );
}

export default App;
