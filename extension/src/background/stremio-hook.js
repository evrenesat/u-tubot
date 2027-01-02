/**
 * The Stremio hook: turns what Stremio reports about a finished episode into a progress write to the u-tubot server.
 * A report can be Stremio's playback completion or its library item state (`_id`, `type: "series"`, `state`).
 * A report that is not a finished episode is ignored.
 */
import { DEFAULT_DEVICE, WATCHED_SHARE, createProgressSync, progressItemForEpisode } from "./progress-sync.js";

export const STREMIO_EPISODE_ID = /^(tt\d{5,10}):(\d+):(\d+)$/;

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

  if (!titleId || !Number.isInteger(season) || !Number.isInteger(episode) || season <= 0 || episode <= 0 || durationMs <= 0) {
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
    device: String(report.device ?? DEFAULT_DEVICE),
    finished: true,
  };
}

function completionFromLibraryItem(item) {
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

  if (durationMs <= 0 || positionMs < durationMs * WATCHED_SHARE) {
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
    device: DEFAULT_DEVICE,
    finished: true,
  };
}

/** The finished-episode completion a Stremio report carries, or null when it reports something else. */
export function finishedEpisodeOf(report) {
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
    const completion = finishedEpisodeOf(input);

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
