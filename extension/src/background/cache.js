/**
 * The storage.session caches of the plan's decision 7: verdicts (2000), ready summaries (500) and captions answers
 * (30). Nothing lives in the background's memory. A backend or token change clears these caches; the IndexedDB
 * caption store is never cleared by it.
 *
 * Eviction rules, the same as the TV app's SummaryCache: a hit counts as a use and the least recently used entry goes
 * first beyond the limit; a Retry drops the summaries of its video; a prompt import, refresh or default change clears
 * the summaries; a backend or token change clears everything. Only ready answers are stored.
 */

export const MAX_VERDICTS = 2000;
export const MAX_SUMMARIES = 500;
export const MAX_CAPTIONS = 30;

const PREFIX = "utubot.cache.";

/**
 * Every read-modify-write of one cache runs after the previous one: a hit that writes back its use time cannot drop an entry a
 * concurrent set stored in between.
 */
const chains = new Map();

function serial(key, task) {
  const previous = chains.get(key) ?? Promise.resolve();
  const next = previous.then(task, task);
  chains.set(key, next.catch(() => {}));
  return next;
}

export function createCache(storage, name, max) {
  const key = PREFIX + name;

  async function readEntries() {
    const values = await storage.session.get([key]);
    return Array.isArray(values?.[key]) ? values[key] : [];
  }

  return {
    get(itemKey) {
      return serial(key, async () => {
        const entries = await readEntries();
        const entry = entries.find((candidate) => candidate.key === itemKey);

        if (!entry) {
          return null;
        }

        entry.at = Date.now();
        await storage.session.set({ [key]: entries });
        return entry.value;
      });
    },

    set(itemKey, value) {
      return serial(key, async () => {
        const entries = (await readEntries()).filter((entry) => entry.key !== itemKey);

        if (entries.length >= max) {
          entries.sort((a, b) => a.at - b.at);
          entries.splice(0, entries.length - max + 1);
        }

        entries.push({ key: itemKey, value, at: Date.now() });
        await storage.session.set({ [key]: entries });
      });
    },

    delete(itemKey) {
      return serial(key, async () => {
        const entries = (await readEntries()).filter((entry) => entry.key !== itemKey);
        await storage.session.set({ [key]: entries });
      });
    },

    deleteWhere(predicate) {
      return serial(key, async () => {
        const entries = (await readEntries()).filter((entry) => !predicate(entry.key));
        await storage.session.set({ [key]: entries });
      });
    },

    clear() {
      return serial(key, () => storage.session.remove([key]));
    },
  };
}

export async function clearSessionCaches(storage) {
  const all = await storage.session.get(null);
  const keys = Object.keys(all ?? {}).filter((key) => key.startsWith(PREFIX) || key === "utubot.openRequests" || key === "utubot.cutSessions");

  if (keys.length > 0) {
    await storage.session.remove(keys);
  }
}

export async function setOpenRequest(storage, videoId, request) {
  const stored = await storage.session.get(["utubot.openRequests"]);
  const requests = { ...(stored?.["utubot.openRequests"] ?? {}), [videoId]: request };
  await storage.session.set({ "utubot.openRequests": requests });
}

export async function takeOpenRequest(storage, videoId) {
  const stored = await storage.session.get(["utubot.openRequests"]);
  const requests = { ...(stored?.["utubot.openRequests"] ?? {}) };
  const request = requests[videoId] ?? null;

  if (request) {
    delete requests[videoId];
    await storage.session.set({ "utubot.openRequests": requests });
  }

  return request;
}

// One `x-session-id` per video for its cut model calls (ai/CONTRACT.md, the cut request): any stable
// id the client picks for the video, generated once and kept in the session storage that a backend or
// token change clears, so every build, retry and follow for the video shares it.
export async function cutSessionId(storage, videoId) {
  const stored = await storage.session.get(["utubot.cutSessions"]);
  const byVideo = { ...(stored?.["utubot.cutSessions"] ?? {}) };
  const id = byVideo[videoId] ?? crypto.randomUUID();
  byVideo[videoId] = id;
  await storage.session.set({ "utubot.cutSessions": byVideo });
  return id;
}
