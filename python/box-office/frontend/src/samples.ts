// Made-up event and venue names, so a demo event takes one click to create. The jokes are for
// people who have spent too long with Postgres.

const pick = <T>(items: readonly T[]): T => items[Math.floor(Math.random() * items.length)];

const ACTS = [
  'The Stonebreakers', 'Post Ingres', 'The Grateful Dead Tuples', 'Rage Against the Vacuum',
  'Queries of the Stone Age', 'Fleetwood MVCC', 'Blink-5432', 'Join Division',
  'Foreign Key Fighters', 'Foreign Data Rappers', 'Red Hot Standbys', 'Earth, Wind & WAL',
  'Crosstab, Stills & Hash', 'Idle in Transaction', 'The Phantom Reads', 'The Rolling Backs',
  'The B-Trees', 'The Cartesian Products', 'Little Bobby Tables', 'Jason B and the Operators',
  'Slonik and the Elephants', 'Skip Locked',
] as const;

const FORMATS = [
  (act: string) => `${act} Live`,
  (act: string) => `${act} Unlogged`,
  (act: string) => `An Evening with ${act}`,
  (act: string) => `${act} RETURNING *`,
  (act: string) => `${act}: The DROP CASCADE Tour`,
  (act: string) => `${act}: The Point-in-Time Recovery Tour`,
] as const;

const SHOWS = [
  'Gone with the WAL', 'To B-Tree or Not to B-Tree', 'Much Ado About NULL',
  'Night of the Living Dead Tuples', 'Fear and Locking in Las Vegas', 'Some Like It HOT',
  'The Postmaster Always Rings Twice', 'Waiting for Autovacuum', 'EXPLAIN ANALYZE This',
  'Dial M for MVCC', 'Lock, Stock and Two-Phase Commit', 'VACUUM FULL: The Musical',
  'Wraparound: Two Billion Transactions Later', 'How Do You Pronounce PostgreSQL? A Debate',
] as const;

const PLACES = [
  'Tom Lane', 'Berkeley', 'Port 5432', 'Shared Buffers', 'Public Schema', 'Checkpoint',
  'Slonik', 'Tablespace',
] as const;

const BUILDINGS = [
  'Theater', 'Hall', 'Ballroom', 'Playhouse', 'Music Hall', 'Opera House', 'Arena', 'Pavilion',
] as const;

const VENUES = [
  'The Connection Pool', 'The PgBouncer (Two-Connection Minimum)', 'Red Rows Amphitheater',
  'Madison Tablespace Garden', 'Royal Albert Heap', 'Fillfactor West', 'CBGIN',
  'The Hot Standby Lounge', 'The TOAST Table',
] as const;

export function sampleEventName(): string {
  if (Math.random() < 0.35) return pick(SHOWS);
  return pick(FORMATS)(pick(ACTS));
}

export function sampleVenue(): string {
  if (Math.random() < 0.5) return pick(VENUES);
  return `${pick(PLACES)} ${pick(BUILDINGS)}`;
}
