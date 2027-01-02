from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .watchalong.schema import SCHEMA as WATCHALONG_SCHEMA

SCHEMA = """
CREATE TABLE IF NOT EXISTS video_meta(
  video_id TEXT PRIMARY KEY, json TEXT NOT NULL, fetched_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS video_meta_channel
  ON video_meta(json_extract(json,'$.channel_id'), fetched_at DESC);
CREATE INDEX IF NOT EXISTS video_meta_source_key
  ON video_meta(json_extract(json,'$.source_key'));
CREATE TABLE IF NOT EXISTS transcripts(
  video_id TEXT PRIMARY KEY, lang TEXT, source TEXT NOT NULL, text TEXT NOT NULL,
  fetched_at REAL NOT NULL, engine TEXT, model TEXT, segments TEXT, job_id TEXT);
CREATE INDEX IF NOT EXISTS transcripts_fetched ON transcripts(fetched_at);
CREATE TABLE IF NOT EXISTS transcript_requests(
  video_id TEXT PRIMARY KEY, user TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '',
  reason TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL, captions_next_at REAL NOT NULL DEFAULT 0,
  next_at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS transcript_parts(
  video_id TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, lang TEXT, engine TEXT, model TEXT,
  segments TEXT NOT NULL, job_id TEXT, speechless INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(video_id, start));
CREATE TABLE IF NOT EXISTS no_captions(
  video_id TEXT PRIMARY KEY, checked_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS video_holds(
  video_id TEXT PRIMARY KEY, kind TEXT NOT NULL, reason TEXT NOT NULL, until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS migrations_done(
  name TEXT PRIMARY KEY, done_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS youtube_gate(
  id INTEGER PRIMARY KEY CHECK(id=1), cooldown_until REAL NOT NULL, strikes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS youtube_gate_class(
  klass TEXT PRIMARY KEY, cooldown_until REAL NOT NULL, strikes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS triage(
  video_id TEXT NOT NULL, topics_hash TEXT NOT NULL, json TEXT NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY(video_id, topics_hash));
CREATE TABLE IF NOT EXISTS deep(
  video_id TEXT PRIMARY KEY, json TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tier2_usage(
  user TEXT NOT NULL, day TEXT NOT NULL, count INTEGER NOT NULL, PRIMARY KEY(user, day));
CREATE TABLE IF NOT EXISTS prompt_sets(
  user TEXT NOT NULL, set_id TEXT NOT NULL, json TEXT NOT NULL, source_url TEXT,
  updated_at REAL NOT NULL, PRIMARY KEY(user, set_id));
CREATE TABLE IF NOT EXISTS user_default(user TEXT PRIMARY KEY, prompt_key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS user_panel_default(user TEXT PRIMARY KEY, prompt_key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS summaries(
  video_id TEXT NOT NULL, prompt_key TEXT NOT NULL, content_hash TEXT NOT NULL,
  language TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY(video_id, prompt_key, content_hash, language));
CREATE TABLE IF NOT EXISTS condensed(
  video_id TEXT NOT NULL, budget INTEGER NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY(video_id, budget));
CREATE TABLE IF NOT EXISTS insights(
  video_id TEXT NOT NULL, language TEXT NOT NULL, json TEXT NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY(video_id, language));
CREATE TABLE IF NOT EXISTS verdicts(
  user TEXT NOT NULL, video_id TEXT NOT NULL, policy_hash TEXT NOT NULL, json TEXT NOT NULL,
  updated_at REAL NOT NULL, PRIMARY KEY(user, video_id));
CREATE TABLE IF NOT EXISTS batch_tasks(
  user TEXT NOT NULL, video_id TEXT NOT NULL, task TEXT NOT NULL, priority INTEGER NOT NULL
  DEFAULT 1, status TEXT NOT NULL, result TEXT, error TEXT, created_at REAL NOT NULL,
  updated_at REAL NOT NULL, PRIMARY KEY(user, video_id, task));
CREATE INDEX IF NOT EXISTS batch_tasks_user ON batch_tasks(user, status, updated_at DESC);
CREATE TABLE IF NOT EXISTS user_subscriptions(
  user TEXT NOT NULL, video_id TEXT NOT NULL, subscribed INTEGER NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY(user, video_id));
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, video_id TEXT NOT NULL, lang TEXT NOT NULL,
  translate_to TEXT, status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0, error TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, kind TEXT NOT NULL DEFAULT 'captions',
  title TEXT, finished_at REAL, attempts INTEGER NOT NULL DEFAULT 0, not_before REAL,
  priority INTEGER NOT NULL DEFAULT 1, klass TEXT NOT NULL DEFAULT 'normal');
CREATE TABLE IF NOT EXISTS job_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, ts REAL NOT NULL,
  stage TEXT NOT NULL, status TEXT NOT NULL, detail TEXT);
CREATE INDEX IF NOT EXISTS job_events_job ON job_events(job_id, id);
CREATE TABLE IF NOT EXISTS media_archive(
  video_id TEXT NOT NULL, sha256 TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'audio',
  format_id TEXT, codec TEXT, bitrate_kbps REAL, language TEXT, original INTEGER NOT NULL DEFAULT 1,
  size INTEGER NOT NULL, ext TEXT NOT NULL, path TEXT NOT NULL, fetched_at REAL NOT NULL,
  job_id TEXT, PRIMARY KEY(video_id, sha256));
CREATE TABLE IF NOT EXISTS captions(
  video_id TEXT NOT NULL, lang TEXT NOT NULL, label TEXT NOT NULL, speakers INTEGER NOT NULL,
  vtt TEXT NOT NULL, created_at REAL NOT NULL, job_id TEXT, PRIMARY KEY(video_id, lang));
CREATE TABLE IF NOT EXISTS stage_cache(
  video_id TEXT NOT NULL, stage TEXT NOT NULL, cache_key TEXT NOT NULL, json TEXT NOT NULL,
  created_at REAL NOT NULL, PRIMARY KEY(video_id, stage, cache_key));
CREATE TABLE IF NOT EXISTS cast_cache(
  key TEXT PRIMARY KEY, json TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS device_tokens(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, token_sha256 TEXT NOT NULL UNIQUE, device TEXT NOT NULL,
  created_at REAL NOT NULL, last_used REAL, ext_version TEXT NOT NULL DEFAULT '', ext_seen_at REAL);
CREATE TABLE IF NOT EXISTS pair_codes(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, code_sha256 TEXT NOT NULL, expires_at REAL NOT NULL,
  used INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS pair_failures(ip TEXT NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS web_logins(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, token_sha256 TEXT NOT NULL UNIQUE, device TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0, used_at REAL);
CREATE INDEX IF NOT EXISTS web_logins_user ON web_logins(user, created_at);
CREATE TABLE IF NOT EXISTS enrollments(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, token_sha256 TEXT NOT NULL UNIQUE, device TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0, used_at REAL);
CREATE INDEX IF NOT EXISTS enrollments_user ON enrollments(user, created_at);
CREATE INDEX IF NOT EXISTS pair_failures_ip ON pair_failures(ip, ts);
CREATE TABLE IF NOT EXISTS policy_overrides(
  user TEXT PRIMARY KEY, json TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings_values(
  user TEXT NOT NULL, device_id TEXT NOT NULL DEFAULT '', key TEXT NOT NULL, json TEXT NOT NULL,
  rev INTEGER NOT NULL, changed_at REAL NOT NULL, PRIMARY KEY(user, device_id, key));
CREATE TABLE IF NOT EXISTS settings_rev(
  user TEXT NOT NULL, device_id TEXT NOT NULL DEFAULT '', key TEXT NOT NULL, rev INTEGER NOT NULL,
  PRIMARY KEY(user, device_id, key));
CREATE TABLE IF NOT EXISTS device_settings_state(
  device_id TEXT PRIMARY KEY, user TEXT NOT NULL, applied_version INTEGER NOT NULL DEFAULT 0,
  applied_at REAL, schema_version INTEGER, app_version TEXT, last_sync_at REAL, migrated_at REAL,
  report_json TEXT);
CREATE TABLE IF NOT EXISTS settings_audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, device_id TEXT NOT NULL DEFAULT '',
  key TEXT NOT NULL, old_json TEXT, new_json TEXT, by_user TEXT, via TEXT NOT NULL,
  actor_device_id TEXT, at REAL NOT NULL, outcome TEXT NOT NULL DEFAULT 'applied');
CREATE INDEX IF NOT EXISTS settings_audit_user ON settings_audit(user, id);
CREATE TABLE IF NOT EXISTS server_settings(
  key TEXT PRIMARY KEY, json TEXT NOT NULL, changed_at REAL NOT NULL, changed_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS server_settings_audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, old_json TEXT NOT NULL, new_json TEXT NOT NULL,
  by_user TEXT NOT NULL, token_id TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS server_settings_audit_at ON server_settings_audit(at);
CREATE TABLE IF NOT EXISTS user_secrets(
  user TEXT NOT NULL, key TEXT NOT NULL, nonce BLOB NOT NULL, ciphertext BLOB NOT NULL,
  key_id TEXT NOT NULL, last4 TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL, rev INTEGER NOT NULL,
  PRIMARY KEY(user, key));
CREATE TABLE IF NOT EXISTS user_secret_rev(user TEXT PRIMARY KEY, rev INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS user_secret_deliveries(
  user TEXT NOT NULL, device_id TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(user, device_id));
CREATE TABLE IF NOT EXISTS device_reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, device_id TEXT NOT NULL DEFAULT '',
  device_name TEXT NOT NULL DEFAULT '', received_at REAL NOT NULL, app_version TEXT NOT NULL DEFAULT '',
  app_flavor TEXT NOT NULL DEFAULT '',
  crashes INTEGER NOT NULL DEFAULT 0, anrs INTEGER NOT NULL DEFAULT 0, errors INTEGER NOT NULL DEFAULT 0,
  size INTEGER NOT NULL, body BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS device_reports_user ON device_reports(user, id);
CREATE TABLE IF NOT EXISTS user_passwords(
  user TEXT PRIMARY KEY, hash TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  id_sha256 TEXT PRIMARY KEY, user TEXT NOT NULL, created_at REAL NOT NULL, last_seen REAL NOT NULL,
  expires_at REAL NOT NULL, ip TEXT, agent TEXT, via TEXT NOT NULL DEFAULT 'password');
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user);
CREATE TABLE IF NOT EXISTS login_failures(scope TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS login_failures_scope ON login_failures(scope, ts);
CREATE TABLE IF NOT EXISTS model_seen(
  provider TEXT NOT NULL, model TEXT NOT NULL, first_seen REAL NOT NULL,
  PRIMARY KEY(provider, model));
CREATE TABLE IF NOT EXISTS usage_daily(
  day TEXT NOT NULL, metric TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(day, metric));
CREATE TABLE IF NOT EXISTS feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, video_id TEXT NOT NULL,
  kind TEXT NOT NULL, correct INTEGER NOT NULL, note TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cut_requests(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, video_id TEXT NOT NULL, source TEXT NOT NULL DEFAULT '',
  preset_id TEXT, prompt TEXT, state TEXT NOT NULL, error TEXT,
  cut_key TEXT, job_id TEXT, raw_answer TEXT, created_at REAL NOT NULL,
  updated_at REAL NOT NULL, finished_at REAL,
  mode TEXT NOT NULL DEFAULT 'quick', progress REAL,
  source_kind TEXT NOT NULL DEFAULT 'youtube', source_key TEXT, release_key TEXT,
   release_duration_ms INTEGER, force INTEGER NOT NULL DEFAULT 0,
   klass TEXT NOT NULL DEFAULT 'normal',
   mode_rule TEXT NOT NULL DEFAULT 'request', channel_id TEXT,
   session_id TEXT);
CREATE TABLE IF NOT EXISTS cut_channel_modes(
  user TEXT NOT NULL, channel_id TEXT NOT NULL, channel_name TEXT, mode TEXT NOT NULL,
  updated_at REAL NOT NULL, PRIMARY KEY(user, channel_id));
CREATE TABLE IF NOT EXISTS auto_cut_channels(
  user TEXT NOT NULL, channel_id TEXT NOT NULL, channel_name TEXT, presets TEXT NOT NULL,
  updated_at REAL NOT NULL, PRIMARY KEY(user, channel_id));
CREATE TABLE IF NOT EXISTS auto_cut_seen_channels(
  user TEXT NOT NULL, channel_id TEXT NOT NULL, channel_name TEXT, seen_at REAL NOT NULL,
  PRIMARY KEY(user, channel_id));
CREATE TABLE IF NOT EXISTS auto_cut_log(
  user TEXT NOT NULL, video_id TEXT NOT NULL, preset_id TEXT NOT NULL, reason TEXT NOT NULL,
  request_id TEXT, created_at REAL NOT NULL, PRIMARY KEY(user, video_id, preset_id));
CREATE TABLE IF NOT EXISTS cut_names(
  user TEXT NOT NULL, prompt_key TEXT NOT NULL, name TEXT NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY(user, prompt_key));
CREATE INDEX IF NOT EXISTS cut_requests_user ON cut_requests(user, created_at);
CREATE INDEX IF NOT EXISTS cut_requests_video ON cut_requests(video_id);
CREATE TABLE IF NOT EXISTS cuts(
  cache_key TEXT PRIMARY KEY, video_id TEXT NOT NULL, version TEXT NOT NULL,
  preset_id TEXT, prompt TEXT, model TEXT NOT NULL, transcript_hash TEXT NOT NULL,
  json TEXT NOT NULL, duration_s REAL, kept_s REAL, created_at REAL NOT NULL,
  mode TEXT NOT NULL DEFAULT 'quick',
  source_kind TEXT NOT NULL DEFAULT 'youtube', source_key TEXT, release_key TEXT,
  release_duration_ms INTEGER,
  algo_version INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS cuts_video ON cuts(video_id);
CREATE TABLE IF NOT EXISTS video_scenes(
  cache_key TEXT PRIMARY KEY, video_id TEXT NOT NULL,
  source_kind TEXT NOT NULL DEFAULT 'youtube', source_key TEXT, release_key TEXT,
  release_duration_ms INTEGER, video_sha256 TEXT NOT NULL, settings_key TEXT NOT NULL,
  scene_cuts TEXT NOT NULL, manifest TEXT NOT NULL, coarse INTEGER NOT NULL DEFAULT 0,
  cap_steps INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS video_scenes_video ON video_scenes(video_id);
CREATE TABLE IF NOT EXISTS scene_descriptions(
  cache_key TEXT PRIMARY KEY, video_id TEXT NOT NULL,
  source_kind TEXT NOT NULL DEFAULT 'youtube', source_key TEXT, release_key TEXT,
  release_duration_ms INTEGER, video_sha256 TEXT NOT NULL, settings_key TEXT NOT NULL,
  model TEXT NOT NULL, prompt_hash TEXT NOT NULL, transcript_hash TEXT NOT NULL,
  json TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS scene_descriptions_video ON scene_descriptions(video_id);
CREATE TABLE IF NOT EXISTS studio_runs(
  request_id TEXT PRIMARY KEY, user TEXT NOT NULL, video_id TEXT NOT NULL, desc_key TEXT,
  sha TEXT, cut_key TEXT, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS studio_runs_video ON studio_runs(video_id, created_at);
CREATE INDEX IF NOT EXISTS studio_runs_cut ON studio_runs(cut_key);
CREATE TABLE IF NOT EXISTS studio_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL, seq INTEGER NOT NULL,
  step TEXT, alias TEXT, model TEXT, effort TEXT, messages BLOB, reasoning TEXT, answer TEXT,
  parsed TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, elapsed_ms INTEGER, error TEXT,
  created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS studio_calls_request ON studio_calls(request_id, seq);
CREATE INDEX IF NOT EXISTS studio_calls_created ON studio_calls(created_at);
CREATE TABLE IF NOT EXISTS studio_frames(
  video_id TEXT NOT NULL, sha TEXT NOT NULL, grid_filename TEXT NOT NULL, idx INTEGER NOT NULL,
  t_ms INTEGER NOT NULL, path TEXT NOT NULL, size INTEGER NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY(video_id, sha, grid_filename, idx));
CREATE INDEX IF NOT EXISTS studio_frames_created ON studio_frames(created_at);
CREATE TABLE IF NOT EXISTS studio_indexed(video_id TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS scene_labels(
  descriptions_key TEXT NOT NULL, source_key TEXT, release_key TEXT,
  segment_id TEXT NOT NULL, start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
  category TEXT NOT NULL, intensity INTEGER NOT NULL, confidence REAL NOT NULL,
  vocab_version INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS scene_labels_source ON scene_labels(source_key, release_key, category);
CREATE TABLE IF NOT EXISTS cut_choices(
  user TEXT NOT NULL, video_id TEXT NOT NULL, preset_id TEXT, request_id TEXT,
  off INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL,
  PRIMARY KEY(user, video_id));
CREATE TABLE IF NOT EXISTS changelog(
  kind TEXT NOT NULL, version TEXT NOT NULL, at REAL NOT NULL, commit_sha TEXT NOT NULL DEFAULT '',
  changes TEXT NOT NULL DEFAULT '[]', PRIMARY KEY(kind, version));
CREATE INDEX IF NOT EXISTS changelog_at ON changelog(kind, at);
CREATE TABLE IF NOT EXISTS phone_changelog(
  version_code INTEGER PRIMARY KEY, version_name TEXT NOT NULL, at REAL NOT NULL,
  notes_title TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS cut_last_presets(
  user TEXT PRIMARY KEY, preset_id TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS feature_models(
  feature TEXT PRIMARY KEY, alias TEXT NOT NULL, changed_at REAL NOT NULL, changed_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feature_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, feature TEXT NOT NULL, alias TEXT NOT NULL, ts REAL NOT NULL,
  elapsed_ms INTEGER NOT NULL DEFAULT 0, prompt_tokens INTEGER NOT NULL DEFAULT 0,
  completion_tokens INTEGER NOT NULL DEFAULT 0, cost REAL);
CREATE INDEX IF NOT EXISTS feature_calls_feature ON feature_calls(feature, ts);
CREATE TABLE IF NOT EXISTS llm_route_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, route TEXT NOT NULL, ts REAL NOT NULL, alias TEXT NOT NULL,
  fallback_used INTEGER NOT NULL DEFAULT 0, ok INTEGER NOT NULL DEFAULT 1, priority TEXT NOT NULL,
  prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
  ttft_ms INTEGER, total_ms INTEGER NOT NULL DEFAULT 0, queue_ms INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS llm_route_calls_route ON llm_route_calls(route, ts);
CREATE TABLE IF NOT EXISTS feature_audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, feature TEXT NOT NULL, from_alias TEXT, to_alias TEXT,
  changed_by TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS inbox(
   id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, video_id TEXT NOT NULL,
   kind TEXT NOT NULL, result_id TEXT NOT NULL DEFAULT '', prompt_key TEXT, title TEXT,
   length_s INTEGER, label TEXT, thumbnail TEXT, channel TEXT, created_at REAL NOT NULL, read_at REAL,
   dismissed INTEGER NOT NULL DEFAULT 0, dismissed_at REAL);
CREATE INDEX IF NOT EXISTS inbox_user ON inbox(user, dismissed, created_at DESC);
CREATE TABLE IF NOT EXISTS device_voice(
  device_id TEXT PRIMARY KEY, user TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
  listen_mode TEXT NOT NULL DEFAULT 'push', speak INTEGER NOT NULL DEFAULT 0,
  consent_version INTEGER, consented_at REAL, updated_at REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS device_voice_user ON device_voice(user);
CREATE TABLE IF NOT EXISTS user_voice(
  user TEXT PRIMARY KEY, retention_days INTEGER, updated_at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS voice_commands(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, device_id TEXT NOT NULL DEFAULT '',
  at REAL NOT NULL, text TEXT NOT NULL DEFAULT '', tool TEXT NOT NULL DEFAULT '',
  args TEXT NOT NULL DEFAULT '{}', outcome TEXT NOT NULL DEFAULT '', marks TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS voice_commands_user ON voice_commands(user, at DESC);
CREATE TABLE IF NOT EXISTS playback_boundaries(
  video_id TEXT PRIMARY KEY, source_sha TEXT NOT NULL, computed_at REAL NOT NULL,
  candidates_json TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS failures(
   id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, component TEXT NOT NULL,
   operation TEXT NOT NULL, category TEXT NOT NULL, video_id TEXT, message TEXT NOT NULL,
   detail TEXT, flagged INTEGER NOT NULL DEFAULT 0, client TEXT);
CREATE INDEX IF NOT EXISTS failures_ts ON failures(ts DESC);
CREATE INDEX IF NOT EXISTS failures_category ON failures(category, ts DESC);
CREATE TABLE IF NOT EXISTS user_providers(
   user TEXT PRIMARY KEY, base_url TEXT NOT NULL, api_key_hash TEXT NOT NULL, api_key TEXT NOT NULL,
   updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS films_library(
   user TEXT PRIMARY KEY, json TEXT NOT NULL, synced_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS film_titles(
   user TEXT NOT NULL, title_id TEXT NOT NULL, type TEXT NOT NULL DEFAULT 'movie',
   name TEXT NOT NULL DEFAULT '', poster TEXT NOT NULL DEFAULT '', updated_ms INTEGER NOT NULL DEFAULT 0,
   PRIMARY KEY(user, title_id));
CREATE TABLE IF NOT EXISTS film_episode_titles(
   title_id TEXT NOT NULL, season INTEGER NOT NULL, episode INTEGER NOT NULL, name TEXT NOT NULL,
   updated_ms INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(title_id, season, episode));
CREATE TABLE IF NOT EXISTS film_episodes(
   title_id TEXT NOT NULL, season INTEGER NOT NULL, episode INTEGER NOT NULL, name TEXT NOT NULL DEFAULT '',
   released_ms INTEGER, PRIMARY KEY(title_id, season, episode));
CREATE TABLE IF NOT EXISTS film_episode_lists(
   title_id TEXT PRIMARY KEY, fetched_ms INTEGER NOT NULL DEFAULT 0, ok_ms INTEGER,
   episode_count INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS film_ratings(
   title_id TEXT PRIMARY KEY, type TEXT NOT NULL DEFAULT '', imdb REAL, imdb_votes INTEGER,
   rt_critics INTEGER, rt_audience INTEGER, year TEXT NOT NULL DEFAULT '', runtime TEXT NOT NULL DEFAULT '',
   fetched_ms INTEGER NOT NULL DEFAULT 0, ok_ms INTEGER, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS film_tvmaze(
   title_id TEXT PRIMARY KEY, show_id INTEGER, episodes_json TEXT NOT NULL DEFAULT '[]',
   fetched_ms INTEGER NOT NULL DEFAULT 0, ok_ms INTEGER, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS film_episode_guests(
   title_id TEXT NOT NULL, season INTEGER NOT NULL, episode INTEGER NOT NULL,
   guests_json TEXT NOT NULL DEFAULT '[]', fetched_ms INTEGER NOT NULL DEFAULT 0, ok_ms INTEGER,
   error TEXT NOT NULL DEFAULT '', PRIMARY KEY(title_id, season, episode));
CREATE TABLE IF NOT EXISTS film_imdb_ratings(
   title_id TEXT PRIMARY KEY, imdb REAL, votes INTEGER, fetched_ms INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS film_imdb_episodes(
   title_id TEXT NOT NULL, season INTEGER NOT NULL, episode INTEGER NOT NULL,
   episode_id TEXT NOT NULL DEFAULT '', imdb REAL, votes INTEGER, fetched_ms INTEGER NOT NULL DEFAULT 0,
   PRIMARY KEY(title_id, season, episode));
CREATE TABLE IF NOT EXISTS film_imdb_state(
   key TEXT PRIMARY KEY, fetched_ms INTEGER NOT NULL DEFAULT 0, ok_ms INTEGER, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS film_states(
   user TEXT NOT NULL, title_id TEXT NOT NULL, video_id TEXT NOT NULL DEFAULT '', state TEXT NOT NULL,
   value INTEGER NOT NULL DEFAULT 0, changed_ms INTEGER NOT NULL DEFAULT 0,
   origin TEXT NOT NULL DEFAULT 'tv', seq INTEGER NOT NULL DEFAULT 0,
   PRIMARY KEY(user, title_id, video_id, state));
CREATE TABLE IF NOT EXISTS film_prefs(
   user TEXT PRIMARY KEY, stremio_sync INTEGER NOT NULL DEFAULT 0, synced_at REAL,
   last_json TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS film_states_seq ON film_states(user, seq);
CREATE TABLE IF NOT EXISTS film_stream_prefs(
   user TEXT NOT NULL, series TEXT NOT NULL, signature TEXT NOT NULL, updated_ms INTEGER NOT NULL DEFAULT 0,
   PRIMARY KEY(user, series));
CREATE TABLE IF NOT EXISTS film_progress(
   user TEXT NOT NULL, id TEXT NOT NULL, title_id TEXT NOT NULL, type TEXT NOT NULL DEFAULT 'movie',
   name TEXT NOT NULL DEFAULT '', poster TEXT NOT NULL DEFAULT '', season INTEGER, episode INTEGER,
   position_ms INTEGER NOT NULL DEFAULT 0, duration_ms INTEGER NOT NULL DEFAULT 0,
   updated_ms INTEGER NOT NULL DEFAULT 0, device TEXT NOT NULL DEFAULT '',
   removed INTEGER NOT NULL DEFAULT 0, seq INTEGER NOT NULL DEFAULT 0,
   PRIMARY KEY(user, id));
CREATE INDEX IF NOT EXISTS film_progress_seq ON film_progress(user, seq);
CREATE TABLE IF NOT EXISTS film_progress_conflicts(
   user TEXT NOT NULL, id TEXT NOT NULL, mine_json TEXT NOT NULL, theirs_json TEXT NOT NULL,
   created_ms INTEGER NOT NULL DEFAULT 0, resolved_ms INTEGER, resolution TEXT NOT NULL DEFAULT '',
   PRIMARY KEY(user, id));
CREATE INDEX IF NOT EXISTS film_progress_conflicts_open ON film_progress_conflicts(user, resolved_ms);
CREATE TABLE IF NOT EXISTS film_progress_stremio_base(
   user TEXT NOT NULL, id TEXT NOT NULL, stremio_last_watched INTEGER NOT NULL DEFAULT 0,
   stremio_offset_ms INTEGER NOT NULL DEFAULT 0, server_updated_ms INTEGER NOT NULL DEFAULT 0,
   seen_ms INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user, id));
CREATE TABLE IF NOT EXISTS film_continue_seen(
   user TEXT NOT NULL, device_id TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0,
   at_ms INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user, device_id));
CREATE TABLE IF NOT EXISTS user_usage(
   user TEXT NOT NULL, day TEXT NOT NULL, cost REAL NOT NULL DEFAULT 0, calls INTEGER NOT NULL DEFAULT 0,
   PRIMARY KEY(user, day));
CREATE TABLE IF NOT EXISTS screen_state(
  device_id TEXT PRIMARY KEY, user TEXT NOT NULL, rev INTEGER NOT NULL, received_at REAL NOT NULL,
  body TEXT NOT NULL, changed_at REAL);
CREATE INDEX IF NOT EXISTS screen_state_user ON screen_state(user, received_at DESC);
CREATE TABLE IF NOT EXISTS screen_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL, user TEXT NOT NULL, rev INTEGER NOT NULL,
  received_at REAL NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS screen_history_device ON screen_history(device_id, id);
CREATE TABLE IF NOT EXISTS screen_asks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, device_id TEXT NOT NULL, question TEXT NOT NULL,
  status TEXT NOT NULL, screen TEXT NOT NULL, answer TEXT, error TEXT, frame_url TEXT, frame BLOB,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS screen_asks_user ON screen_asks(user, created_at DESC);
CREATE TABLE IF NOT EXISTS research_tasks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, device_id TEXT, question TEXT NOT NULL,
  mode TEXT NOT NULL, status TEXT NOT NULL, screen TEXT NOT NULL, answer TEXT, error TEXT, frame BLOB,
  cache_key TEXT NOT NULL, cached INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  finished_at REAL);
CREATE INDEX IF NOT EXISTS research_tasks_user ON research_tasks(user, id DESC);
CREATE INDEX IF NOT EXISTS research_tasks_cache ON research_tasks(user, cache_key, status, finished_at);
CREATE TABLE IF NOT EXISTS research_sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, subject_kind TEXT NOT NULL, subject_id TEXT,
  subject_key TEXT NOT NULL, title TEXT NOT NULL, thumbnail TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS research_sessions_user ON research_sessions(user, id DESC);
CREATE INDEX IF NOT EXISTS research_sessions_subject ON research_sessions(user, subject_key);
CREATE TABLE IF NOT EXISTS research_steps(
  task_id INTEGER NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, at REAL NOT NULL,
  PRIMARY KEY(task_id, seq));
CREATE TABLE IF NOT EXISTS research_urls(
  user TEXT NOT NULL, url TEXT NOT NULL, task_id INTEGER NOT NULL, PRIMARY KEY(user, url));
CREATE INDEX IF NOT EXISTS research_urls_task ON research_urls(task_id);
CREATE TABLE IF NOT EXISTS intent_verdicts(
  day TEXT NOT NULL, kind TEXT NOT NULL, reason TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(day, kind, reason));
CREATE TABLE IF NOT EXISTS research_searches(
  cache_key TEXT PRIMARY KEY, language TEXT NOT NULL DEFAULT '', results TEXT NOT NULL,
  created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS research_pages(
  cache_key TEXT PRIMARY KEY, url TEXT NOT NULL, final_url TEXT, status INTEGER,
  state TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', via TEXT NOT NULL DEFAULT 'plain',
  title TEXT, date TEXT, image TEXT, text TEXT, text_sha256 TEXT, bytes INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS research_pages_created ON research_pages(created_at);
CREATE TABLE IF NOT EXISTS briefings(
  user TEXT NOT NULL, id TEXT NOT NULL, json TEXT NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY(user, id));
CREATE INDEX IF NOT EXISTS briefings_created ON briefings(created_at);
CREATE TABLE IF NOT EXISTS research_robots(
  host TEXT PRIMARY KEY, body TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reading_sites(
  url TEXT PRIMARY KEY, site_name TEXT NOT NULL DEFAULT '', visit_count INTEGER NOT NULL DEFAULT 0,
  last_read_at REAL, sign_in_status TEXT NOT NULL DEFAULT 'unknown');
CREATE INDEX IF NOT EXISTS reading_sites_last_read ON reading_sites(last_read_at DESC);
CREATE TABLE IF NOT EXISTS taste_profiles(
  user TEXT PRIMARY KEY, computed_at REAL NOT NULL, version INTEGER NOT NULL, source_counts TEXT NOT NULL DEFAULT '{}',
  profile TEXT NOT NULL, brief TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS taste_exclusions(
  user TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, PRIMARY KEY(user, kind, key));
CREATE TABLE IF NOT EXISTS taste_prefs(user TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS taste_title_meta(
  title_id TEXT PRIMARY KEY, genres TEXT NOT NULL DEFAULT '[]', year INTEGER, runtime_min INTEGER,
  updated_ms INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS taste_meta_state(
  title_id TEXT PRIMARY KEY, fetched_ms INTEGER NOT NULL DEFAULT 0, ok_ms INTEGER,
  attempts INTEGER NOT NULL DEFAULT 0, next_ms INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS film_audio_evidence(
  file_key TEXT PRIMARY KEY, audio_lang TEXT NOT NULL DEFAULT '', evidence_json TEXT NOT NULL,
  updated_ms INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS film_subtitle_sync(
  file_key TEXT NOT NULL, subtitle_sha TEXT NOT NULL, verdict TEXT NOT NULL,
  offset_ms INTEGER NOT NULL DEFAULT 0, scale REAL NOT NULL DEFAULT 1.0,
  confidence TEXT NOT NULL DEFAULT 'low', anchors INTEGER NOT NULL DEFAULT 0,
  windows INTEGER NOT NULL DEFAULT 0, median_error_ms INTEGER NOT NULL DEFAULT 0,
  updated_ms INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(file_key, subtitle_sha));
CREATE TABLE IF NOT EXISTS briefing_assets(
  id TEXT PRIMARY KEY, mime TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
  bytes INTEGER NOT NULL, origin TEXT NOT NULL, credit TEXT NOT NULL DEFAULT '',
  license TEXT NOT NULL DEFAULT '', page_url TEXT NOT NULL DEFAULT '', data BLOB NOT NULL,
  created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS briefing_assets_created ON briefing_assets(created_at);
CREATE TABLE IF NOT EXISTS briefing_resolved(
  source_url TEXT PRIMARY KEY, asset_id TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS briefing_queries(
  query TEXT NOT NULL, language TEXT NOT NULL, asset_id TEXT NOT NULL,
  created_at REAL NOT NULL, PRIMARY KEY(query, language));
CREATE INDEX IF NOT EXISTS briefing_queries_created ON briefing_queries(created_at);
"""

TASTE_META_COLUMNS = {
    "languages": "TEXT NOT NULL DEFAULT '[]'",
    "cast_names": "TEXT NOT NULL DEFAULT '[]'",
    "type": "TEXT NOT NULL DEFAULT 'movie'",
}

JOB_COLUMNS = {
    "kind": "TEXT NOT NULL DEFAULT 'captions'",
    "title": "TEXT",
    "finished_at": "REAL",
    "attempts": "INTEGER NOT NULL DEFAULT 0",
    "not_before": "REAL",
    "priority": "INTEGER NOT NULL DEFAULT 1",
    "force": "INTEGER NOT NULL DEFAULT 0",
    "klass": "TEXT NOT NULL DEFAULT 'normal'",
    "focus_s": "REAL",
}
# The model name a user pinned for their own upstream (UTB-423-9); '' means the server's alias is
# sent, as before. Additive only: the CREATE TABLE above stays, older rows read as ''.
USER_PROVIDER_COLUMNS = {"model": "TEXT NOT NULL DEFAULT ''"}
POLICY_COLUMNS = {"version": "INTEGER NOT NULL DEFAULT 0", "updated_at": "REAL NOT NULL DEFAULT 0"}
TRANSCRIPT_COLUMNS = {
    "engine": "TEXT",
    "model": "TEXT",
    "segments": "TEXT",
    "job_id": "TEXT",
    "words": "TEXT",
    "caption_kind": "TEXT",
    "origin": "TEXT",
}
CAPTION_COLUMNS = {"job_id": "TEXT", "timing_version": "INTEGER", "timing": "TEXT"}
CONDENSED_COLUMNS = {"unit": "TEXT NOT NULL DEFAULT 'tokens'"}
ARCHIVE_COLUMNS = {"last_used_at": "REAL"}
PART_COLUMNS = {"speechless": "INTEGER NOT NULL DEFAULT 0"}
TRANSCRIPT_REQUEST_COLUMNS = {"attempts": "INTEGER NOT NULL DEFAULT 0"}
FILM_PREFS_COLUMNS = {
    "subtitle_json": "TEXT NOT NULL DEFAULT ''",
    "progress_conflict": "TEXT NOT NULL DEFAULT 'ask'",
}
# The per-episode details a series screen shows (UTB-1255): a short synopsis, the episode's own IMDb id,
# its runtime in minutes and a still image, all optional and read from the catalogue's `videos[]`.
FILM_EPISODE_COLUMNS = {
    "synopsis": "TEXT",
    "imdb_id": "TEXT",
    "runtime_min": "INTEGER",
    "still": "TEXT",
    "score": "REAL",
    "score_source": "TEXT",
    "votes": "INTEGER",
    "guest_json": "TEXT",
}
# The cast of the series (UTB-1094-2): a JSON list of names, `name (character)` when the catalogue item names the
# character; empty string when there is none.
FILM_EPISODE_LIST_COLUMNS = {"cast_json": "TEXT NOT NULL DEFAULT ''"}
PERSONA_COLUMNS = {"no_gap_mode": "TEXT NOT NULL DEFAULT 'speak'"}
SCREEN_HISTORY_COLUMNS = {"changed_at": "REAL", "sampled_at": "REAL"}
SCREEN_STATE_COLUMNS = {"changed_at": "REAL"}
SCREEN_ASK_COLUMNS = {"frame": "BLOB"}
RESEARCH_PAGES_COLUMNS = {"image": "TEXT"}
RESEARCH_COLUMNS = {
    "asr_loop": "INTEGER NOT NULL DEFAULT 0",
    "onset_at": "REAL",
    "onset_source": "TEXT",
    "mode_reason": "TEXT",
    "raw_question": "TEXT",
    "session_id": "INTEGER",
    "parent_id": "INTEGER",
    "speech_state": "TEXT",
    "speech_count": "INTEGER",
    "no_future": "INTEGER NOT NULL DEFAULT 0",
    "background": "INTEGER NOT NULL DEFAULT 0",
    "answer_lang": "TEXT",
    "speech_reason": "TEXT",
    "lang_source": "TEXT",
    "scene": "TEXT",
    "spoken_detail": "TEXT NOT NULL DEFAULT 'medium'",
}
CUT_REQUEST_COLUMNS = {
    "mode": "TEXT NOT NULL DEFAULT 'quick'",
    "progress": "REAL",
    "source_kind": "TEXT NOT NULL DEFAULT 'youtube'",
    "source_key": "TEXT",
    "release_key": "TEXT",
    "release_duration_ms": "INTEGER",
    "force": "INTEGER NOT NULL DEFAULT 0",
    "refetch": "INTEGER NOT NULL DEFAULT 0",
    "adjust_from": "TEXT",
    "model": "TEXT",
}
CUTS_COLUMNS = {
    "mode": "TEXT NOT NULL DEFAULT 'quick'",
    "source_kind": "TEXT NOT NULL DEFAULT 'youtube'",
    "source_key": "TEXT",
    "release_key": "TEXT",
    "release_duration_ms": "INTEGER",
    "algo_version": "INTEGER NOT NULL DEFAULT 0",
    # The user whose own upstream built this cut; NULL for every cut the server made (shared).
    "user": "TEXT",
}
CUT_REQUEST_CLASS_COLUMNS = {"klass": "TEXT NOT NULL DEFAULT 'normal'"}
CUT_REQUEST_MODE_COLUMNS = {
    "mode_rule": "TEXT NOT NULL DEFAULT 'request'",
    "channel_id": "TEXT",
}
# An automatic cut (a film's Trailer, a channel rule) waits behind every cut a viewer asked for.
CUT_REQUEST_BACKGROUND_COLUMNS = {"background": "INTEGER NOT NULL DEFAULT 0"}
# A viewer's session id for one video's cuts: sent by the client as `x-session-id` so the model's
# session affinity and prompt cache stay with the video across its repeated calls (map/reduce,
# repair rounds, several presets). Added read-only for the client, written on the create/fill calls.
CUT_REQUEST_SESSION_COLUMNS = {"session_id": "TEXT"}
# The extension version a paired browser last reported and when it did (UTB-1641). Empty on a TV, on the
# phone and on a browser that has not called this server since the revision added the columns.
DEVICE_TOKEN_COLUMNS = {"ext_version": "TEXT NOT NULL DEFAULT ''", "ext_seen_at": "REAL"}
# The channel name carried with an inbox result (UTB-3550): additive, null on rows written before it.
INBOX_COLUMNS = {"channel": "TEXT"}
DEVICE_REPORT_COLUMNS = {"app_flavor": "TEXT NOT NULL DEFAULT ''"}
# The route the new TV must use and who made the enrollment link (UTB-4014); empty on ordinary links.
ENROLLMENT_COLUMNS = {"route": "TEXT NOT NULL DEFAULT ''", "created_by": "TEXT NOT NULL DEFAULT ''"}
MODE_RULE_REQUEST = "request"
MODE_RULE_CHANNEL = "channel"
MODE_RULE_USER = "user"
MODE_RULE_SERVER = "server"
MAX_CHANNEL_ID_CHARS = 64
MAX_CHANNEL_NAME_CHARS = 120
METADATA_ONLY = "metadata_only"


DB_FILE_MODE = 0o600


class Database:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        if str(path) != ":memory:":
            # the file holds users' own provider keys: owner-only, like users.toml
            Path(path).chmod(DB_FILE_MODE)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute(
                "PRAGMA secure_delete=ON"
            )  # a blanked secret leaves no copy in a free page
            self._conn.executescript(SCHEMA)
            self._conn.executescript(WATCHALONG_SCHEMA)
            self._migrate()
            self._conn.commit()

    def _add_missing_columns(self, table: str, columns: dict[str, str]) -> None:
        have = {row["name"] for row in self._conn.execute(f"PRAGMA table_info({table})")}
        for column, ddl in columns.items():
            if column not in have:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def _migrate(self) -> None:
        self._add_missing_columns("jobs", JOB_COLUMNS)
        self._add_missing_columns("user_providers", USER_PROVIDER_COLUMNS)
        self._add_missing_columns("policy_overrides", POLICY_COLUMNS)
        self._add_missing_columns("transcripts", TRANSCRIPT_COLUMNS)
        self._add_missing_columns("captions", CAPTION_COLUMNS)
        self._add_missing_columns("condensed", CONDENSED_COLUMNS)
        self._add_missing_columns("media_archive", ARCHIVE_COLUMNS)
        self._add_missing_columns("transcript_requests", TRANSCRIPT_REQUEST_COLUMNS)
        self._add_missing_columns("transcript_parts", PART_COLUMNS)
        self._add_missing_columns("film_prefs", FILM_PREFS_COLUMNS)
        self._add_missing_columns("taste_title_meta", TASTE_META_COLUMNS)
        self._add_missing_columns("film_episodes", FILM_EPISODE_COLUMNS)
        self._add_missing_columns("film_episode_lists", FILM_EPISODE_LIST_COLUMNS)
        self._add_missing_columns("research_pages", RESEARCH_PAGES_COLUMNS)
        self._add_missing_columns("research_tasks", RESEARCH_COLUMNS)
        self._add_missing_columns("personas", PERSONA_COLUMNS)
        self._add_missing_columns("screen_history", SCREEN_HISTORY_COLUMNS)
        self._add_missing_columns("screen_state", SCREEN_STATE_COLUMNS)
        self._add_missing_columns("screen_asks", SCREEN_ASK_COLUMNS)
        self._conn.execute(
            "UPDATE screen_history SET changed_at=received_at-1.0, sampled_at=received_at WHERE changed_at IS NULL"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS screen_history_changed ON screen_history(device_id, changed_at)"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS research_tasks_session ON research_tasks(session_id, id)"
        )
        self._add_missing_columns("cut_requests", CUT_REQUEST_COLUMNS)
        self._add_missing_columns("cuts", CUTS_COLUMNS)
        self._add_missing_columns("cut_requests", CUT_REQUEST_CLASS_COLUMNS)
        self._add_missing_columns("cut_requests", CUT_REQUEST_MODE_COLUMNS)
        self._add_missing_columns("cut_requests", CUT_REQUEST_BACKGROUND_COLUMNS)
        self._add_missing_columns("cut_requests", CUT_REQUEST_SESSION_COLUMNS)
        self._add_missing_columns("device_tokens", DEVICE_TOKEN_COLUMNS)
        self._add_missing_columns("inbox", INBOX_COLUMNS)
        self._add_missing_columns("device_reports", DEVICE_REPORT_COLUMNS)
        self._add_missing_columns("enrollments", ENROLLMENT_COLUMNS)
        # Subscription state used to be written into the shared per-video row, where one user's
        # answer leaked into every other user's verdict. It is per user now.
        self._conn.execute(
            "UPDATE video_meta SET json=json_remove(json,'$.is_subscribed')"
            " WHERE json_type(json,'$.is_subscribed') IS NOT NULL"
        )
        # Holds written while yt-dlp's missing download format was read as "unavailable": the video
        # is asked again at its next request. Once: later "unavailable" holds are true ones.
        self._once(
            "video_holds_unavailable_v1",
            "DELETE FROM video_holds WHERE kind='failed' AND reason='unavailable'",
        )
        # Progress rows pulled from Stremio add-on error clips (a short clip played a few seconds) pinned a series
        # nobody watches to the front of Continue watching. Remove them once.
        self._migrate_film_progress_error_clips()
        # Rows written when a transcript could not be fetched: nothing may be built on a title alone.
        self._migrate_asr_cache_v4()
        self._conn.execute("DELETE FROM transcripts WHERE source=?", [METADATA_ONLY])
        self._conn.execute("DELETE FROM summaries WHERE source=?", [METADATA_ONLY])
        self._conn.execute(
            "DELETE FROM insights WHERE json LIKE ?", [f'%"source": "{METADATA_ONLY}"%']
        )

    def _once(self, name: str, sql: str) -> None:
        """Run the statement `sql` the first time this database opens under `name`, never again."""
        if self._conn.execute("SELECT 1 FROM migrations_done WHERE name=?", [name]).fetchone():
            return
        self._conn.execute(sql)
        self._conn.execute(
            "INSERT INTO migrations_done(name, done_at) VALUES(?, ?)", [name, time.time()]
        )

    def _migrate_film_progress_error_clips(self) -> None:
        """Delete once the Stremio progress rows of add-on error clips: Stremio device, duration under two minutes and
        position under the 30 s floor. They were pulled from a short clip and pinned an unwatched series first."""
        from .film_continue import FLOOR_MS, MIN_FINISH_DURATION_MS
        from .film_progress import STREMIO_DEVICE

        self._once(
            "film_progress_stremio_error_clips_v1",
            f"DELETE FROM film_progress WHERE device='{STREMIO_DEVICE}' AND removed=0"
            f" AND duration_ms < {MIN_FINISH_DURATION_MS} AND position_ms < {FLOOR_MS}",
        )

    def _migrate_asr_cache_v4(self) -> None:
        """Carry the v4 ASR cache rows over to the v5 one-cache layout, so no speech recognition
        already paid for is run again.

        v4 keys were `v4:{audio}:{want_words}:{language}:{separation}[:wm-...]`; v5 keys are
        `v5:{audio}:{separation}:{language}` with the strongest answer (words, real or mixed times)
        per key. Old rows stay in place; an existing v5 row is never replaced. Idempotent."""
        from .captions.asr import normalize_language

        rows = self._conn.execute(
            "SELECT video_id, cache_key, json, created_at FROM stage_cache"
            " WHERE stage='asr' AND cache_key LIKE 'v4:%'"
        ).fetchall()
        best: dict[tuple[str, str], tuple[tuple[int, int, float], str, float]] = {}
        for row in rows:
            parts = row["cache_key"].split(":")
            if len(parts) < 5:
                continue
            _, audio_sha, _, requested, separation = parts[:5]
            try:
                payload = json.loads(row["json"])
            except (ValueError, TypeError):
                continue
            if not isinstance(payload, dict):
                continue
            langclass = normalize_language(payload.get("language")) or (
                None if requested == "auto" else requested
            )
            payload["v"] = 5
            key = f"v5:{audio_sha}:{separation}:{langclass or 'auto'}"
            rank = (
                int(bool(payload.get("words"))),
                int(payload.get("word_timing") in ("real", "mixed")),
                row["created_at"],
            )
            slot = (row["video_id"], key)
            if slot not in best or rank > best[slot][0]:
                best[slot] = (rank, json.dumps(payload, ensure_ascii=False), row["created_at"])
        for (video_id, key), (_, blob, created_at) in best.items():
            self._conn.execute(
                "INSERT OR IGNORE INTO stage_cache(video_id,stage,cache_key,json,created_at)"
                " VALUES(?,?,?,?,?)",
                [video_id, "asr", key, blob, created_at],
            )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Several statements as one commit: all of them land, or none does (the lock is held throughout)."""
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def execute(self, sql: str, params: Iterable[Any] = ()) -> None:
        with self._lock:
            self._conn.execute(sql, tuple(params))
            self._conn.commit()

    def scrub(self) -> None:
        """Rewrite the file and truncate the WAL, so values that were blanked or deleted leave no trace in it."""
        with self._lock:
            self._conn.commit()
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._conn.execute("VACUUM")
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def execute_id(self, sql: str, params: Iterable[Any] = ()) -> int:
        """An INSERT: the row id it got."""
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return int(cur.lastrowid or 0)

    def execute_rc(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur.rowcount

    def one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchone()

    def all(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def get_json(self, table: str, where: str, params: Iterable[Any], ttl_s: float | None = None):
        row = self.one(
            f"SELECT json, {self._ts_col(table)} AS ts FROM {table} WHERE {where}", params
        )
        if row is None:
            return None
        if ttl_s is not None and time.time() - row["ts"] > ttl_s:
            return None
        return json.loads(row["json"])

    @staticmethod
    def _ts_col(table: str) -> str:
        return {"video_meta": "fetched_at", "verdicts": "updated_at"}.get(table, "created_at")
