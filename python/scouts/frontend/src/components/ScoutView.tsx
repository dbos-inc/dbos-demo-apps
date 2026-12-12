import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError, api } from '../api';
import type { Scout } from '../types';
import { usePolling } from '../usePolling';
import { BriefPanel } from './BriefPanel';
import { MessageItem } from './MessageItem';

function describeStatus(scout: Scout) {
  if (scout.active.includes('start')) return 'Getting ready…';
  if (scout.active.includes('find_stories')) return 'Checking Hacker News now…';
  if (scout.last_check?.failed) return 'The last check failed. The next one will cover the gap.';
  if (!scout.last_checked) return 'Not checked yet.';
  const at = new Date(scout.last_checked).toLocaleString([], {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
  const result = scout.last_check?.result;
  if (!result) return `Last checked ${at}.`;
  if (result.looked_at === 0) return `Last checked ${at}. Nothing new.`;
  const stories = result.looked_at === 1 ? 'story' : 'stories';
  const sent = result.sent === 0 ? 'none' : result.sent;
  return `Last checked ${at}. Looked at ${result.looked_at} new ${stories}, sent ${sent}.`;
}

interface Props {
  id: string;
  onGone: () => void;
}

export function ScoutView({ id, onGone }: Props) {
  const [busy, setBusy] = useState(false);
  const { data: scout, error, refresh } = usePolling(() => api.get(id), busy ? 1000 : 3000);
  const [draft, setDraft] = useState('');
  // A message that has been sent but that the scout hasn't read yet
  const [pending, setPending] = useState<{ id?: string; text: string } | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [showBrief, setShowBrief] = useState(false);
  const feed = useRef<HTMLDivElement>(null);

  const active = scout?.active ?? [];
  const arrived = pending?.id !== undefined && scout?.messages.some((m) => m.id === pending.id);
  const waiting = pending !== null && !arrived;
  const thinking = waiting || active.includes('on_message');

  useEffect(() => setBusy(active.length > 0 || pending !== null), [active.length, pending]);

  useEffect(() => {
    if (arrived) setPending(null);
  }, [arrived]);

  useEffect(() => {
    if (error instanceof ApiError && error.status === 404) onGone();
  }, [error, onGone]);

  const count = scout?.message_count ?? 0;
  const read = scout?.read_count ?? 0;
  useEffect(() => {
    if (count > read) api.markRead(id, count).catch(() => {});
  }, [id, count, read]);

  // Show the newest message, starting from the top if it's a report
  useLayoutEffect(() => {
    const newest = feed.current?.lastElementChild as HTMLElement | null | undefined;
    if (!newest) return;
    const isReport = newest.classList.contains('report');
    feed.current?.scrollTo({ top: isReport ? newest.offsetTop : feed.current.scrollHeight });
  }, [count, waiting, thinking]);

  const attempt = async (action: () => Promise<unknown>, problem: string) => {
    setFailed(null);
    try {
      await action();
      await refresh();
      return true;
    } catch {
      setFailed(problem);
      return false;
    }
  };

  const say = async (text: string) => {
    setPending({ text });
    const sent = await attempt(async () => {
      const message = await api.say(id, text);
      setPending({ id: message.id, text });
    }, "Couldn't send your message. Please try again.");
    if (!sent) setPending(null);
    return sent;
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || waiting) return;
    setDraft('');
    if (!(await say(text))) setDraft(text);
  };

  if (!scout) return <p className="loading">Loading…</p>;

  return (
    <div className="scout-view">
      <section className="conversation">
        <header>
          <div>
            <h2>{scout.brief?.name ?? 'New scout'}</h2>
            <p aria-live="polite">
              {scout.paused && <strong>Paused. </strong>}
              {describeStatus(scout)}
            </p>
          </div>
          <button
            className="brief-toggle"
            aria-expanded={showBrief}
            onClick={() => setShowBrief(!showBrief)}
          >
            {showBrief ? 'Hide brief' : 'Show brief'}
          </button>
        </header>
        <div className="feed" ref={feed} tabIndex={0} aria-label="Reports and chat">
          {scout.messages.map((m) => (
            <MessageItem
              key={m.id}
              message={m}
              disabled={waiting}
              onReject={(title) => say(`Not for me: “${title}”`)}
            />
          ))}
          {count === 0 && !waiting && (
            <p className="empty">
              {active.length > 0
                ? 'Looking for stories from the past week…'
                : "Nothing worth your time yet. I'll write when I find something."}
            </p>
          )}
          {waiting && <div className="bubble you">{pending?.text}</div>}
          {thinking && <div className="bubble scout">Thinking…</div>}
        </div>
        {failed && (
          <p className="error" role="alert">
            {failed}
          </p>
        )}
        <form className="composer" onSubmit={submit}>
          <input
            aria-label="Message this scout"
            placeholder="Message this scout"
            maxLength={4000}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={!scout.brief}
          />
          <button className="primary" disabled={!draft.trim() || waiting}>
            Send
          </button>
        </form>
      </section>
      {scout.brief && scout.schedule && !active.includes('start') && (
        <BriefPanel
          className={showBrief ? 'brief open' : 'brief'}
          brief={scout.brief}
          schedule={scout.schedule}
          paused={scout.paused}
          checking={active.includes('find_stories')}
          onSave={async (brief, schedule) => {
            await api.edit(id, brief, schedule);
            await refresh();
          }}
          onCheck={() => attempt(() => api.check(id), "Couldn't start a check. Please try again.")}
          onPause={() =>
            attempt(
              () => (scout.paused ? api.resume(id) : api.pause(id)),
              "Couldn't change the schedule. Please try again.",
            )
          }
          onDelete={async () => {
            if (await attempt(() => api.remove(id), "Couldn't delete this scout.")) onGone();
          }}
        />
      )}
    </div>
  );
}
