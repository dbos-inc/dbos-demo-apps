import type { ReactNode } from 'react';
import { STATUS_LABELS } from '../format';
import type { EventStatus } from '../types';

export type Tone = 'neutral' | 'green' | 'red' | 'cyan' | 'lily' | 'yellow';

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

const EVENT_TONES: Record<EventStatus, Tone> = {
  draft: 'neutral',
  on_sale: 'green',
  closed: 'neutral',
  cancelled: 'red',
};

export function EventBadge({ status }: { status: EventStatus }) {
  return <Badge tone={EVENT_TONES[status]}>{STATUS_LABELS[status]}</Badge>;
}
