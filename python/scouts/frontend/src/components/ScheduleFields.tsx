import type { Frequency, Schedule } from '../types';

const FREQUENCIES: Record<Frequency, string> = {
  hourly: 'Every hour',
  daily: 'Every day',
  weekdays: 'Every weekday',
  weekly: 'Every Monday',
};

export const defaultSchedule = (): Schedule => ({
  frequency: 'daily',
  hour: 8,
  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
});

const formatHour = (hour: number) =>
  new Date(2000, 0, 1, hour).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

export function describeSchedule(s: Schedule) {
  if (s.frequency === 'hourly') return FREQUENCIES.hourly;
  const zone = s.timezone.replace(/_/g, ' ');
  return `${FREQUENCIES[s.frequency]} at ${formatHour(s.hour)} (${zone})`;
}

interface Props {
  value: Schedule;
  onChange: (schedule: Schedule) => void;
}

export function ScheduleFields({ value, onChange }: Props) {
  return (
    <div className="schedule">
      <label>
        Check
        <select
          value={value.frequency}
          onChange={(e) => onChange({ ...value, frequency: e.target.value as Frequency })}
        >
          {Object.entries(FREQUENCIES).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {value.frequency !== 'hourly' && (
        <label>
          At
          <select
            value={value.hour}
            onChange={(e) => onChange({ ...value, hour: Number(e.target.value) })}
          >
            {Array.from({ length: 24 }, (_, hour) => (
              <option key={hour} value={hour}>
                {formatHour(hour)}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}
