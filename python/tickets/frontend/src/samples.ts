// Made-up event and venue names, so a demo event takes one click to create

const pick = <T>(items: readonly T[]): T => items[Math.floor(Math.random() * items.length)];

const ADJECTIVES = [
  'Velvet', 'Midnight', 'Electric', 'Paper', 'Copper', 'Silver', 'Northern', 'Hollow',
  'Golden', 'Neon', 'Quiet', 'Wild', 'Crimson', 'Lucky', 'Static', 'Summer',
] as const;

const NOUNS = [
  'Owls', 'Lanterns', 'Foxes', 'Comets', 'Tides', 'Sparrows', 'Engines', 'Echoes',
  'Harbors', 'Wolves', 'Satellites', 'Orchards', 'Ravens', 'Rivers', 'Kites', 'Mirrors',
] as const;

const FORMATS = [
  (act: string) => `${act} Live`,
  (act: string) => `${act} in Concert`,
  (act: string) => `${act}: The Farewell Tour`,
  (act: string) => `An Evening with ${act}`,
  (act: string) => `${act} Unplugged`,
  (act: string) => `${act} and Friends`,
] as const;

const SHOWS = [
  'Late Night Comedy Hour', 'Winter Jazz Festival', 'Symphony Under the Stars',
  'The Improv Showdown', 'Spoken Word Slam', 'Swing Dance Night', 'Film Score Gala',
  'Battle of the Bands', 'Silent Disco', 'Puppet Opera Matinee',
] as const;

const PLACES = [
  'Harbor Street', 'Lakeside', 'Old Mill', 'Riverside', 'Union Square', 'Elm Park',
  'Granite', 'Foundry', 'Westgate', 'Bluebell', 'Lighthouse', 'Station Road',
] as const;

const BUILDINGS = [
  'Theater', 'Hall', 'Ballroom', 'Playhouse', 'Music Hall', 'Opera House', 'Arena',
  'Social Club', 'Auditorium', 'Pavilion',
] as const;

export function sampleEventName(): string {
  if (Math.random() < 0.25) return pick(SHOWS);
  return pick(FORMATS)(`The ${pick(ADJECTIVES)} ${pick(NOUNS)}`);
}

export function sampleVenue(): string {
  if (Math.random() < 0.2) return `The ${pick(ADJECTIVES)} Room`;
  return `${pick(PLACES)} ${pick(BUILDINGS)}`;
}
