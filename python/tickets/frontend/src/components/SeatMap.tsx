import { memo, useMemo, type CSSProperties } from 'react';
import type { Seat } from '../types';

type Look = 'available' | 'selected' | 'held-mine' | 'held' | 'sold-mine' | 'sold';

const DESCRIPTIONS: Record<Look, string> = {
  available: 'available',
  selected: 'selected',
  'held-mine': 'held by you',
  held: 'held',
  'sold-mine': 'yours',
  sold: 'sold',
};

function look(seat: Seat, customer: string, selected: Set<string>): Look {
  const mine = seat.customer !== null && seat.customer === customer;
  if (seat.status === 'held') return mine ? 'held-mine' : 'held';
  if (seat.status === 'sold') return mine ? 'sold-mine' : 'sold';
  return selected.has(seat.id) ? 'selected' : 'available';
}

interface Props {
  seats: Seat[];
  seatsPerRow: number;
  customer: string;
  selected: string[];
  canSelect: boolean;
  onToggle: (id: string) => void;
}

/** The seats in a grid, a row per letter */
export const SeatMap = memo(function SeatMap(props: Props) {
  const { seats, seatsPerRow, customer, canSelect, onToggle } = props;
  const selected = useMemo(() => new Set(props.selected), [props.selected]);
  const rows = useMemo(() => {
    const byRow = new Map<string, Seat[]>();
    for (const seat of seats) byRow.set(seat.row, [...(byRow.get(seat.row) ?? []), seat]);
    return [...byRow.entries()];
  }, [seats]);

  // Up to 40 seats a row: the more seats, the smaller each one
  const cell = seatsPerRow > 30 ? 15 : seatsPerRow > 20 ? 18 : 22;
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
            const l = look(seat, customer, selected);
            const pickable = l === 'available' || l === 'selected';
            const who = seat.customer && !l.endsWith('mine') ? ` by ${seat.customer}` : '';
            const label = `${seat.id}, ${DESCRIPTIONS[l]}${who}`;
            return (
              <button
                key={seat.id}
                className={`seat ${l}`}
                style={{ gridColumn: seat.number + 1 }}
                title={label}
                aria-label={label}
                aria-pressed={pickable ? l === 'selected' : undefined}
                disabled={!pickable || !canSelect}
                onClick={() => onToggle(seat.id)}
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

export function SeatLegend() {
  const items: [Look, string][] = [
    ['available', 'Available'],
    ['selected', 'Selected'],
    ['held-mine', 'Held by you'],
    ['held', 'Held by others'],
    ['sold-mine', 'Your tickets'],
    ['sold', 'Sold'],
  ];
  return (
    <ul className="legend">
      {items.map(([l, text]) => (
        <li key={l}>
          <span className={`seat ${l}`} aria-hidden="true" />
          {text}
        </li>
      ))}
    </ul>
  );
}
