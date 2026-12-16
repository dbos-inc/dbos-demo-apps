/** An event's date, like a page of a wall calendar */
export function DateBlock({ iso }: { iso: string }) {
  const date = new Date(iso);
  const part = (options: Intl.DateTimeFormatOptions) => date.toLocaleDateString([], options);
  return (
    <time className="date-block" dateTime={iso}>
      <span>{part({ month: 'short' })}</span>
      <strong>{part({ day: 'numeric' })}</strong>
      <span>{part({ weekday: 'short' })}</span>
    </time>
  );
}
