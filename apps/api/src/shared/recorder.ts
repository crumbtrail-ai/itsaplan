import { createHash, timingSafeEqual } from 'node:crypto';
import { db } from '@repo/db';
import { sql } from 'drizzle-orm';

// What this api tells the recorder that stands before it: who is signed in, once per
// answer. The recorder takes the header off again, so no caller sees it.
//
// The other half works on a private copy only, where a recorded request is run once more as
// the person who made it. Two locks have to be open for that: a key in the environment, and
// the digest of the same key in the copy's own database. The live database never holds it.
const LIVE_ID = /^[0-9a-f]{1,16}\.[0-9]{1,20}$/;
const REPLAY_ID = /^s\.[0-9]{1,18}$/;
const USER_HEADER = 'X-Crumbtrail-User';

const given = process.env.CRUMBTRAIL_REPLAY_KEY ?? '';
const key = given.length >= 32 ? given : null;
if (given) {
  console.error(
    'CRITICAL: CRUMBTRAIL_REPLAY_KEY is set. It belongs on a private copy only. Remove it if real people use this api.',
  );
}

const digest = (text: string) => createHash('sha256').update(text, 'utf8').digest();

let copy = false;
async function onCopy(): Promise<boolean> {
  if (copy || !key) return copy;
  try {
    const rows = await db.execute(
      sql`select 1 from crumbtrail_scan.copy_mark where key_digest = ${digest(key).toString('hex')}`,
    );
    copy = [...rows].length > 0;
  } catch {
    // No such table: not a copy.
  }
  return copy;
}

const idOf = (request: Request) =>
  (request.headers.get('x-crumbtrail-request') ?? '').split(',').pop()!.trim();

// The person a replayed request runs as, or null: always null outside a private copy.
export async function replayedUserId(request: Request): Promise<string | null> {
  if (!key || !REPLAY_ID.test(idOf(request)) || !(await onCopy())) return null;
  const sent = request.headers.get('x-crumbtrail-replay-key') ?? '';
  if (!timingSafeEqual(digest(key), digest(sent))) return null;
  return request.headers.get('x-crumbtrail-run-as');
}

export async function nameSignedIn(
  request: Request,
  headers: Record<string, unknown>,
  userId: string,
): Promise<void> {
  const id = idOf(request);
  if (LIVE_ID.test(id) || (REPLAY_ID.test(id) && (await onCopy()))) headers[USER_HEADER] = userId;
}
