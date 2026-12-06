// The follow-up mic on an answer page: a tap marks the open answer, and the transcript that comes back becomes its follow-up
// only while the mark is fresh and that answer is still the open page. Anything else is a new question.

export const FOLLOW_UP_MAX_MS = 60_000;

export function createFollowUp({ now = () => Date.now() } = {}) {
  let pending = null;
  return {
    mark(id) {
      pending = { id, at: now() };
    },
    // A recording runs as long as the user lets it; the window starts again when it ends and the transcript is made.
    renew() {
      if (pending) pending.at = now();
    },
    clear() {
      pending = null;
    },
    // `openId` is the answer on screen (null on any other page). Always forgets the mark.
    take(openId) {
      const mine = pending;
      pending = null;
      if (!mine || !openId || mine.id !== openId) return null;
      return now() - mine.at < FOLLOW_UP_MAX_MS ? mine.id : null;
    },
  };
}
