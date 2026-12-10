import { ApiError } from '../api';

/** Says so when the server can't be reached. Pages poll, so they recover by themselves. */
export function Offline({ error }: { error: unknown }) {
  // The development server answers 500 for a backend that isn't running
  if (error === null || (error instanceof ApiError && error.status < 500)) return null;
  return (
    <p className="banner" role="alert">
      Can't reach the server. Retrying…
    </p>
  );
}
