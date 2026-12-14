import type { Message } from '../types';

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

interface Props {
  message: Message;
  disabled: boolean;
  onReject: (title: string) => void;
}

export function MessageItem({ message, disabled, onReject }: Props) {
  if (message.kind !== 'report') {
    return <div className={`bubble ${message.kind}`}>{message.text}</div>;
  }
  const at = new Date(message.at).toLocaleString([], {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
  return (
    <section className="report">
      <h3>{at}</h3>
      {message.entries.map(({ story, why, discussion }) => (
        <article key={story.id}>
          <h4>
            <a
              href={`https://news.ycombinator.com/item?id=${story.id}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              {story.title}
            </a>
          </h4>
          <p>{why}</p>
          {discussion && (
            <p>
              <strong>In the thread:</strong> {discussion}
            </p>
          )}
          <footer>
            <span>
              Posted {new Date(story.posted_at).toLocaleDateString([], { month: 'short', day: 'numeric' })}
            </span>
            <span>
              {plural(story.points, 'point')}, {plural(story.comments, 'comment')}
            </span>
            {story.url?.startsWith('http') && (
              <a href={story.url} target="_blank" rel="noopener noreferrer">
                Read article
              </a>
            )}
            <button disabled={disabled} onClick={() => onReject(story.title)}>
              Not for me
            </button>
          </footer>
        </article>
      ))}
    </section>
  );
}
