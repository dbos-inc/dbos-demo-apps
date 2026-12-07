import type { Brief, Schedule, Scout, ScoutSummary } from './types';

export class ApiError extends Error {
  status: number;

  constructor(status: number) {
    super(`Request failed with status ${status}`);
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/scouts${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError(response.status);
  return response.json();
}

type Id = { id: string };

export const api = {
  list: () => request<ScoutSummary[]>('GET', ''),
  create: (interest: string, schedule: Schedule) =>
    request<Id>('POST', '', { interest, schedule }),
  get: (id: string) => request<Scout>('GET', `/${id}`),
  edit: (id: string, brief: Brief, schedule: Schedule) =>
    request<null>('PUT', `/${id}`, { brief, schedule }),
  remove: (id: string) => request<null>('DELETE', `/${id}`),
  say: (id: string, text: string) => request<Id>('POST', `/${id}/messages`, { text }),
  check: (id: string) => request<Id>('POST', `/${id}/check`),
  pause: (id: string) => request<null>('POST', `/${id}/pause`),
  resume: (id: string) => request<null>('POST', `/${id}/resume`),
  markRead: (id: string, count: number) => request<null>('POST', `/${id}/read`, { count }),
};
