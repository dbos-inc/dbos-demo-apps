import { useState, type FormEvent } from 'react';
import { api } from '../api';
import { ScheduleFields, defaultSchedule } from './ScheduleFields';

const EXAMPLES = [
  'How Postgres works inside, and lessons from running it at scale. Skip release announcements.',
  'How engineers build and run AI agents in production. Skip product launches.',
  'The Rust language itself, not apps that happen to be written in it.',
];

export function NewScout({ onCreated }: { onCreated: (id: string) => void }) {
  const [interest, setInterest] = useState('');
  const [schedule, setSchedule] = useState(defaultSchedule);
  const [creating, setCreating] = useState(false);
  const [failed, setFailed] = useState(false);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setFailed(false);
    try {
      onCreated((await api.create(interest, schedule)).id);
    } catch {
      setFailed(true);
      setCreating(false);
    }
  };

  return (
    <form className="new-scout" onSubmit={create}>
      <h2>What should this scout look for?</h2>
      <p>
        It will watch Hacker News on your schedule, read the discussions, and write to you only when
        something is worth your time.
      </p>
      <textarea
        aria-label="What should this scout look for?"
        rows={4}
        maxLength={2000}
        placeholder="Describe what you care about, and anything to skip"
        value={interest}
        onChange={(e) => setInterest(e.target.value)}
        autoFocus
      />
      <div className="examples">
        <span>Try an example:</span>
        {EXAMPLES.map((example) => (
          <button type="button" key={example} onClick={() => setInterest(example)}>
            {example}
          </button>
        ))}
      </div>
      <ScheduleFields value={schedule} onChange={setSchedule} />
      <button className="primary" disabled={creating || !interest.trim()}>
        {creating ? 'Creating…' : 'Create scout'}
      </button>
      {failed && (
        <p className="error" role="alert">
          Couldn't create the scout. Please try again.
        </p>
      )}
    </form>
  );
}
