import type {
  CheckoutResult,
  EventDetail,
  EventSummary,
  Hold,
  NewEvent,
  NewHold,
  Payment,
  Ticket,
  Waiter,
} from './types';

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    super(describeDetail(detail) ?? `Request failed with status ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

// FastAPI errors are {"detail": ...}: a string, a refusal {reason, message}, or a list of
// validation problems
function describeDetail(detail: unknown): string | null {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map((d) => (d && typeof d.msg === 'string' ? d.msg : null));
    return messages.filter(Boolean).join('; ') || null;
  }
  if (detail && typeof detail === 'object' && 'message' in detail) {
    const { message } = detail as { message: unknown };
    if (typeof message === 'string') return message;
  }
  return null;
}

/** The server's own words for a failed request, or `fallback` */
export function errorMessage(e: unknown, fallback: string) {
  return e instanceof ApiError && describeDetail(e.detail) ? e.message : fallback;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = (await response.json()).detail;
    } catch {
      // Not JSON
    }
    throw new ApiError(response.status, detail);
  }
  return response.json();
}

const enc = encodeURIComponent;

export const api = {
  events: () => request<{ events: EventSummary[] }>('GET', '/events').then((r) => r.events),
  createEvent: (event: NewEvent) => request<EventSummary>('POST', '/events', event),
  event: (id: string) => request<EventDetail>('GET', `/events/${enc(id)}`),
  open: (id: string) => request<EventSummary>('POST', `/events/${enc(id)}/open`),
  close: (id: string) => request<EventSummary>('POST', `/events/${enc(id)}/close`),
  cancel: (id: string) => request<{ status: string }>('POST', `/events/${enc(id)}/cancel`),
  sales: (id: string) =>
    request<{ payments: Payment[] }>('GET', `/events/${enc(id)}/sales`).then((r) => r.payments),

  sendCrowd: (id: string) => request<{ status: string }>('POST', `/events/${enc(id)}/crowd`),

  enterDraw: (eventId: string, customer: string) =>
    request<{ entered: boolean }>('POST', `/events/${enc(eventId)}/draw`, { customer }),

  joinWaitlist: (eventId: string, waiter: Waiter) =>
    request<{ waitlist: Waiter[] }>('POST', `/events/${enc(eventId)}/waitlist`, waiter),
  leaveWaitlist: (eventId: string, customer: string) =>
    request<{ waitlist: Waiter[] }>(
      'DELETE',
      `/events/${enc(eventId)}/waitlist?customer=${enc(customer)}`,
    ),

  hold: (eventId: string, hold: NewHold) =>
    request<Hold>('POST', `/events/${enc(eventId)}/holds`, hold),
  holds: (eventId: string, customer: string) =>
    request<{ holds: Hold[] }>(
      'GET',
      `/events/${enc(eventId)}/holds?customer=${enc(customer)}`,
    ).then((r) => r.holds),
  getHold: (id: string) => request<Hold>('GET', `/holds/${enc(id)}`),
  release: (id: string) => request<Hold>('DELETE', `/holds/${enc(id)}`),
  checkout: (id: string, card: string) =>
    request<CheckoutResult>('POST', `/holds/${enc(id)}/checkout`, { card }),

  crash: () => request<null>('POST', '/crash'),

  tickets: (customer: string) =>
    request<{ tickets: Ticket[] }>('GET', `/customers/${enc(customer)}/tickets`).then(
      (r) => r.tickets,
    ),
};
