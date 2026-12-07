export interface ScoutSummary {
  id: string;
  name: string;
  unread: number;
}

export interface Brief {
  name: string;
  interest: string;
  skip: string[];
  queries: string[];
}

export type Frequency = 'hourly' | 'daily' | 'weekdays' | 'weekly';

export interface Schedule {
  frequency: Frequency;
  hour: number;
  timezone: string;
}

export interface Entry {
  story: {
    id: string;
    title: string;
    url: string | null;
    points: number;
    comments: number;
    posted_at: string;
  };
  why: string;
  discussion: string;
}

export type Message = { id: string; at: string } & (
  | { kind: 'report'; entries: Entry[] }
  | { kind: 'you' | 'scout'; text: string }
);

export interface Scout {
  id: string;
  // Both are null for a moment, until a new scout starts
  brief: Brief | null;
  schedule: Schedule | null;
  paused: boolean;
  last_checked: string | null;
  last_check: {
    failed: boolean;
    result: { looked_at: number; sent: number } | null;
  } | null;
  // The methods this scout is running or about to run
  active: string[];
  messages: Message[];
  message_count: number;
  read_count: number;
}
