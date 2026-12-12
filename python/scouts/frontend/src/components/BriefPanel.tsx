import { useState, type FormEvent } from 'react';
import type { Brief, Schedule } from '../types';
import { ScheduleFields, describeSchedule } from './ScheduleFields';

interface Props {
  className: string;
  brief: Brief;
  schedule: Schedule;
  paused: boolean;
  checking: boolean;
  onSave: (brief: Brief, schedule: Schedule) => Promise<void>;
  onCheck: () => void;
  onPause: () => void;
  onDelete: () => void;
}

export function BriefPanel(props: Props) {
  const { className, brief, schedule, paused, checking } = props;
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);

  if (editing) {
    return (
      <aside className={className} aria-label="Brief">
        <BriefForm
          brief={brief}
          schedule={schedule}
          onCancel={() => setEditing(false)}
          onSave={async (b, s) => {
            await props.onSave(b, s);
            setEditing(false);
          }}
        />
      </aside>
    );
  }

  return (
    <aside className={className} aria-label="Brief">
      <h3>Looking for</h3>
      <p>{brief.interest}</p>
      {brief.skip.length > 0 && (
        <>
          <h3>Skip</h3>
          <ul>
            {brief.skip.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </>
      )}
      <h3>Searches</h3>
      <p>{brief.queries.join(', ')}</p>
      <h3>Checks</h3>
      <p>{paused ? 'Paused' : describeSchedule(schedule)}</p>
      <div className="actions">
        <button onClick={() => setEditing(true)}>Edit brief</button>
        <button onClick={props.onCheck} disabled={checking}>
          {checking ? 'Checking…' : 'Check now'}
        </button>
        <button onClick={props.onPause}>{paused ? 'Resume' : 'Pause'}</button>
        {!deleting && <button onClick={() => setDeleting(true)}>Delete</button>}
      </div>
      {deleting && (
        <div className="confirm" role="alert">
          <p>Delete this scout and everything it remembers?</p>
          <div className="actions">
            <button className="primary" onClick={props.onDelete}>
              Delete
            </button>
            <button onClick={() => setDeleting(false)}>Keep</button>
          </div>
        </div>
      )}
    </aside>
  );
}

const toLines = (text: string) =>
  [...new Set(text.split('\n').map((line) => line.trim()))].filter(Boolean);

interface FormProps {
  brief: Brief;
  schedule: Schedule;
  onSave: (brief: Brief, schedule: Schedule) => Promise<void>;
  onCancel: () => void;
}

function BriefForm({ brief, schedule: initialSchedule, onSave, onCancel }: FormProps) {
  const [name, setName] = useState(brief.name);
  const [interest, setInterest] = useState(brief.interest);
  const [skip, setSkip] = useState(brief.skip.join('\n'));
  const [queries, setQueries] = useState(brief.queries.join('\n'));
  const [schedule, setSchedule] = useState(initialSchedule);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const searches = toLines(queries);
    if (searches.length < 1 || searches.length > 6) {
      setError('Enter 1 to 6 searches.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({ name, interest, skip: toLines(skip), queries: searches }, schedule);
    } catch {
      setError("Couldn't save your changes. Please try again.");
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save}>
      <label>
        Name
        <input required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Looking for
        <textarea
          required
          rows={5}
          maxLength={2000}
          value={interest}
          onChange={(e) => setInterest(e.target.value)}
        />
      </label>
      <label>
        Skip, one per line
        <textarea rows={3} value={skip} onChange={(e) => setSkip(e.target.value)} />
      </label>
      <label>
        Searches, one per line
        <textarea rows={4} value={queries} onChange={(e) => setQueries(e.target.value)} />
      </label>
      <ScheduleFields value={schedule} onChange={setSchedule} />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button className="primary" disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
