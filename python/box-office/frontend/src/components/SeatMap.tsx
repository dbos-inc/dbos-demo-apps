import { memo, useMemo, type CSSProperties } from 'react';
import type { Seat } from '../types';

// Buyers see 'taken', where organizers see whether the seat is held or sold
export type Look =
  | 'available'
  | 'selected'
  | 'held-mine'
  | 'sold-mine'
  | 'taken'
  | 'held'
  | 'sold';

const LABELS: Record<Look, string> = {
  available: 'Available',
  selected: 'Selected',
  'held-mine': 'Reserved for you',
  'sold-mine': 'Your tickets',
  taken: 'Taken',
  held: 'Held',
  sold: 'Sold',
};

function look(seat: Seat, customer: string | undefined, selected: Set<string>, overview: boolean): Look {
  if (seat.status === 'available') return selected.has(seat.id) ? 'selected' : 'available';
  if (overview) return seat.status;
  if (seat.customer !== customer) return 'taken';
  return seat.status === 'held' ? 'held-mine' : 'sold-mine';
}

interface Props {
  seats: Seat[];
  seatsPerRow: number;
  /** Whose seats to mark as theirs */
  customer?: string;
  selected?: string[];
  /** Without it, seats can't be selected */
  onToggle?: (id: string) => void;
  /** Smaller seats, each showing whose it is */
  overview?: boolean;
}

/** The seats in a grid, a row per letter */
export const SeatMap = memo(function SeatMap(props: Props) {
  const { seats, seatsPerRow, customer, onToggle, overview = false } = props;
  const selected = useMemo(() => new Set(props.selected), [props.selected]);
  const rows = useMemo(() => {
    const byRow = new Map<string, Seat[]>();
    for (const seat of seats) byRow.set(seat.row, [...(byRow.get(seat.row) ?? []), seat]);
    return [...byRow.entries()];
  }, [seats]);

  // Up to 40 seats a row: the more seats, the smaller each one
  const cell = overview ? 12 : seatsPerRow > 30 ? 15 : seatsPerRow > 20 ? 18 : 22;
  const style = { '--cell': `${cell}px`, '--cols': seatsPerRow } as CSSProperties;

  return (
    <div className="seat-map" style={style}>
      <div className="stage">Stage</div>
      <div className="seat-row numbers" aria-hidden="true">
        <span />
        {Array.from({ length: seatsPerRow }, (_, i) => (
          <span key={i}>{i + 1}</span>
        ))}
        <span />
      </div>
      {rows.map(([row, rowSeats]) => (
        <div className="seat-row" key={row}>
          <span className="row-label">{row}</span>
          {rowSeats.map((seat) => {
            const l = look(seat, customer, selected, overview);
            const pickable = l === 'available' || l === 'selected';
            const who = overview && seat.customer ? `, ${seat.customer}` : '';
            const label = `${seat.id}: ${LABELS[l]}${who}`;
            const shared = {
              className: `seat ${l}`,
              style: { gridColumn: seat.number + 1 },
              title: label,
            };
            return overview ? (
              <span key={seat.id} role="img" aria-label={label} {...shared} />
            ) : (
              <button
                key={seat.id}
                aria-label={label}
                aria-pressed={pickable ? l === 'selected' : undefined}
                disabled={!pickable || !onToggle}
                onClick={() => onToggle?.(seat.id)}
                {...shared}
              />
            );
          })}
          <span className="row-label" style={{ gridColumn: seatsPerRow + 2 }}>
            {row}
          </span>
        </div>
      ))}
    </div>
  );
});

export function SeatLegend({ looks }: { looks: Look[] }) {
  return (
    <ul className="legend">
      {looks.map((l) => (
        <li key={l}>
          <span className={`seat ${l}`} aria-hidden="true" />
          {LABELS[l]}
        </li>
      ))}
    </ul>
  );
}
