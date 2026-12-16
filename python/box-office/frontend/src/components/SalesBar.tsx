import type { EventSummary } from '../types';

/** Sold, held and available seats as one bar */
export function SalesBar({ counts }: { counts: EventSummary['counts'] }) {
  const total = counts.sold + counts.held + counts.available || 1;
  const pct = (n: number) => `${(100 * n) / total}%`;
  return (
    <span
      className="sales-bar"
      role="img"
      aria-label={`${counts.sold} sold, ${counts.held} held, ${counts.available} available`}
    >
      <span className="sold" style={{ width: pct(counts.sold) }} />
      <span className="held" style={{ width: pct(counts.held) }} />
    </span>
  );
}
