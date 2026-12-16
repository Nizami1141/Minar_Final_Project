// Local PostgreSQL + PostGIS for development, no install needed (PGlite over the Postgres wire protocol).
// Usage:  npm run db        -> postgresql://postgres@127.0.0.1:5433/postgres
// Data is kept in backend/db/.pgdata. Delete that folder to reload schema.sql + seed.sql.
// With Docker or a real PostgreSQL, use docker-compose.yml instead; the backend code is the same.

import { PGlite } from '@electric-sql/pglite';
import { postgis } from '@electric-sql/pglite-postgis';
import { pgcrypto } from '@electric-sql/pglite/contrib/pgcrypto';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const dataDir = path.join(here, '.pgdata');
const port = Number(process.env.MINAR_DB_PORT || 5433);
const fresh = !existsSync(dataDir);

const db = await PGlite.create({ dataDir, extensions: { postgis, pgcrypto } });
if (fresh) {
  for (const file of ['schema.sql', 'seed.sql']) {
    await db.exec(readFileSync(path.join(here, file), 'utf8'));
    console.log(`loaded ${file}`);
  }
}

const server = new PGLiteSocketServer({ db, port, host: '127.0.0.1', maxConnections: 4 });
await server.start();
console.log(`MinaR dev database: postgresql://postgres@127.0.0.1:${port}/postgres`);

const stop = async () => {
  await server.stop();
  await db.close();
  process.exit(0);
};
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
