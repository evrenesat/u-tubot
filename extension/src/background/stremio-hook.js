/**
 * The Stremio hook: turns what Stremio reports about a finished episode into a progress write to the u-tubot server.
 * A report can be Stremio's playback completion or its library item state (`_id`, `type: "series"`, `state`).
 * A report that is not a finished episode is ignored.
 */
import { DEFAULT_DEVICE, WATCHED_SHARE, createProgressSync, progressItemForEpisode } from "./progress-sync.js";

export const STREMIO_EPISODE_ID = /^(tt\d{5,10}):(\d{1,3}):(\d{1,4})$/;
const MAX_BITFIELD_BYTES = 64 * 1024;

/** `{titleId, season, episode}` of a Stremio video id, or null when it is a film or another id. */
export function parseStremioEpisode(videoId) {
  const match = STREMIO_EPISODE_ID.exec(String(videoId ?? "").trim());

  if (!match) {
    return null;
  }

  return { titleId: match[1], season: Number(match[2]), episode: Number(match[3]) };
}

function isoToMs(value) {
  if (typeof value !== "string" || !value) {
    return 0;
  }

  const parsed = Date.parse(value);

  return Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
}

async function inflateBits(packed) {
  const stream = new Blob([packed]).stream().pipeThrough(new DecompressionStream("deflate"));
  const bits = new Uint8Array(await new Response(stream).arrayBuffer());

  return bits.length <= MAX_BITFIELD_BYTES ? bits : null;
}

/**
 * Decode a Stremio `state.watched` field (`{anchor_video}:{anchor_length}:{base64(zlib(bits))}`), or null when
 * it is empty or malformed. Bit `i` is `bits[i / 8] >> i % 8` (stremio-watched-bitfield).
 */
async function parseWatchedField(raw) {
  if (typeof raw !== "string" || !raw) {
    return null;
  }

  const parts = raw.split(":");

  if (parts.length < 3) {
    return null;
  }

  const encoded = parts.pop();
  const length = Number(parts.pop());

  if (!Number.isInteger(length) || length < 1 || !/^[A-Za-z0-9+/]+={0,2}$/.test(encoded)) {
    return null;
  }

  let bits;

  try {
    bits = await inflateBits(Uint8Array.from(atob(encoded), (char) => char.charCodeAt(0)));
  } catch {
    return null;
  }

  if (!bits) {
    return null;
  }

  return { anchorVideo: parts.join(":"), anchorLength: length, bits };
}

/** The `[season, episode]` pairs the watched bitfield proves for this series (as the server's `watched_episodes`). */
async function provenWatchedEpisodes(itemId, raw) {
  const field = await parseWatchedField(raw);
  const anchor = field ? parseStremioEpisode(field.anchorVideo) : null;

  if (!field || !anchor || anchor.titleId !== itemId) {
    return [];
  }

  const anchorIndex = field.anchorLength - 1;
  const has = (index) => {
    const byte = Math.floor(index / 8);

    return index >= 0 && byte < field.bits.length && ((field.bits[byte] >> (index % 8)) & 1) === 1;
  };
  const watched = [];

  if (has(anchorIndex)) {
    watched.push([anchor.season, anchor.episode]);
  }

  if (anchor.season === 1 && anchorIndex === anchor.episode - 1) {
    for (let index = 0; index <= anchorIndex; index += 1) {
      if (has(index)) {
        watched.push([1, index + 1]);
      }
    }
  }

  return watched;
}

function completionFromReport(report) {
  if (!report || typeof report !== "object") {
    return null;
  }

  const explicitFinished = report.finished === true || report.completed === true || report.ended === true;
  const video = parseStremioEpisode(report.video_id ?? report.videoId ?? report.episodeId);
  const titleId = String(report.title_id ?? report.titleId ?? report.imdbId ?? video?.titleId ?? "");
  const season = Number(report.season ?? video?.season ?? 0);
  const episode = Number(report.episode ?? video?.episode ?? 0);
  const durationMs = Number(report.duration_ms ?? report.durationMs ?? report.duration ?? 0);
  const positionMs = Number(report.position_ms ?? report.positionMs ?? report.timeOffset ?? report.time_offset_ms ?? 0);

  if (!titleId || !Number.isInteger(season) || !Number.isInteger(episode) || season < 0 || episode <= 0 || durationMs <= 0) {
    return null;
  }

  const finished = explicitFinished || positionMs >= durationMs * WATCHED_SHARE;

  if (!finished) {
    return null;
  }

  return {
    titleId,
    title_id: titleId,
    type: "series",
    name: String(report.name ?? report.title ?? ""),
    poster: String(report.poster ?? ""),
    season,
    episode,
    positionMs: positionMs >= durationMs * WATCHED_SHARE ? positionMs : durationMs,
    durationMs,
    updatedMs: Number(report.updated_ms ?? report.updatedMs ?? report.lastWatched_ms ?? isoToMs(report.lastWatched ?? report.last_watched)),
    device: report.device != null ? String(report.device) : "",
    finished: true,
  };
}

async function completionFromLibraryItem(item) {
  if (!item || typeof item !== "object" || item.type !== "series") {
    return null;
  }

  const state = item.state ?? {};
  const itemId = item._id ?? item.id ?? "";
  const video = parseStremioEpisode(state.video_id ?? state.videoId);

  if (!video || itemId !== video.titleId) {
    return null;
  }

  const durationMs = Number(state.duration ?? 0);
  const positionMs = Number(state.timeOffset ?? state.time_offset_ms ?? 0);
  const watchedPairs = await provenWatchedEpisodes(itemId, state.watched);
  const watchedBit = watchedPairs.some(([season, episode]) => season === video.season && episode === video.episode);
  const finishedByPosition = durationMs > 0 && positionMs >= durationMs * WATCHED_SHARE;

  if (durationMs <= 0 || (!watchedBit && !finishedByPosition)) {
    return null;
  }

  return {
    titleId: itemId,
    title_id: itemId,
    type: "series",
    name: String(item.name ?? ""),
    poster: String(item.poster ?? ""),
    season: video.season,
    episode: video.episode,
    positionMs: positionMs >= durationMs * WATCHED_SHARE ? positionMs : durationMs,
    durationMs,
    updatedMs: isoToMs(state.lastWatched ?? item._mtime),
    device: item.device != null ? String(item.device) : "",
    finished: true,
  };
}

/** The finished-episode completion a Stremio report carries, or null when it reports something else. */
export async function finishedEpisodeOf(report) {
  if (report?.type === "series" && report?.state && (report._id || report.id)) {
    return completionFromLibraryItem(report);
  }

  return completionFromReport(report);
}

/**
 * The hook used by the extension background. `report(report)` sends a finished episode to the server once, through
 * progress-sync's retry-once-and-log path; a non-finished report sends nothing.
 */
export function createStremioHook({
  storage,
  fetchImpl = globalThis.fetch,
  log = console.warn,
  now = () => Date.now(),
  timeoutMs = undefined,
  version = "",
  device = DEFAULT_DEVICE,
}) {
  const sync = createProgressSync({ storage, fetchImpl, log, now, timeoutMs, version });

  async function report(input) {
    const completion = await finishedEpisodeOf(input);

    if (!completion) {
      return { ok: false, skipped: true, attempts: 0 };
    }

    const item = progressItemForEpisode({
      ...completion,
      updatedMs: completion.updatedMs || now(),
      device: completion.device || device,
    });

    return sync.send(item);
  }

  return { report };
}
