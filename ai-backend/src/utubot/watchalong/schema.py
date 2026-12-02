"""Tables of watch along. Additive only (`ai-backend/AGENTS.md`): a rollback needs no database step."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS personas(
  id TEXT PRIMARY KEY, user TEXT NOT NULL, slug TEXT NOT NULL, name TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '', system_prompt TEXT NOT NULL,
  traits_json TEXT NOT NULL DEFAULT '{}', voice_id TEXT NOT NULL DEFAULT '',
  research_json TEXT NOT NULL DEFAULT '{}', talkativeness INTEGER NOT NULL DEFAULT 50,
  cooldown_s INTEGER NOT NULL DEFAULT 90, language TEXT NOT NULL DEFAULT 'en',
  depth TEXT NOT NULL DEFAULT '', strategy TEXT NOT NULL DEFAULT '', frame_s INTEGER NOT NULL DEFAULT 0,
  roles_json TEXT NOT NULL DEFAULT '{}', builtin INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, archived_at REAL,
  UNIQUE(user, slug));
CREATE TABLE IF NOT EXISTS persona_versions(
  persona_id TEXT NOT NULL, version INTEGER NOT NULL, body_json TEXT NOT NULL,
  changed_by_kind TEXT NOT NULL DEFAULT 'user', changed_by_id TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'form', summary TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL,
  PRIMARY KEY(persona_id, version));
CREATE TABLE IF NOT EXISTS room_sessions(
  id TEXT PRIMARY KEY, room_id TEXT NOT NULL DEFAULT 'default', user TEXT NOT NULL,
  persona_id TEXT NOT NULL, persona_version INTEGER NOT NULL DEFAULT 1, device_id TEXT,
  state TEXT NOT NULL DEFAULT 'watching', depth TEXT NOT NULL DEFAULT '', strategy TEXT NOT NULL DEFAULT '',
  strategy_used TEXT NOT NULL DEFAULT '', strategy_reason TEXT NOT NULL DEFAULT '',
  frame_s INTEGER NOT NULL DEFAULT 0, talk_delta INTEGER NOT NULL DEFAULT 0, threshold_bias REAL NOT NULL DEFAULT 0,
  quiet_until REAL, subject_key TEXT NOT NULL DEFAULT '', video_id TEXT NOT NULL DEFAULT '',
  seen_until_s REAL NOT NULL DEFAULT 0, skipped_json TEXT NOT NULL DEFAULT '[]',
  watched_json TEXT NOT NULL DEFAULT '[]',
  roles_json TEXT NOT NULL DEFAULT '{}', depth_drop INTEGER NOT NULL DEFAULT 0,
  started_at REAL NOT NULL, ended_at REAL);
CREATE INDEX IF NOT EXISTS room_sessions_user ON room_sessions(user, started_at);
CREATE TABLE IF NOT EXISTS context_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, subject_key TEXT NOT NULL, kind TEXT NOT NULL,
  start_s REAL NOT NULL, end_s REAL NOT NULL, knows_until_s REAL NOT NULL, text TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT '', settings_key TEXT NOT NULL DEFAULT '', slot INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL,
  UNIQUE(subject_key, kind, start_s, slot, source, settings_key));
CREATE INDEX IF NOT EXISTS context_items_subject ON context_items(subject_key, knows_until_s);
CREATE TABLE IF NOT EXISTS prewatch_jobs(
  subject_key TEXT NOT NULL, depth TEXT NOT NULL, stage TEXT NOT NULL DEFAULT 'captions',
  done_until_s REAL NOT NULL DEFAULT 0, total_s REAL NOT NULL DEFAULT 0, chunks_done INTEGER NOT NULL DEFAULT 0,
  chunks_total INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'running', error TEXT,
  engine_s REAL NOT NULL DEFAULT 0, updated_at REAL NOT NULL, PRIMARY KEY(subject_key, depth));
CREATE TABLE IF NOT EXISTS utterances(
  id INTEGER PRIMARY KEY AUTOINCREMENT, seq INTEGER, user TEXT NOT NULL, room_session_id TEXT NOT NULL,
  at REAL NOT NULL, role TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL, persona_id TEXT, persona_version INTEGER, video_id TEXT, position_s REAL,
  interest REAL, note TEXT, state TEXT NOT NULL, drop_reason TEXT, speak_at_position REAL,
  expires_position REAL, speech_state TEXT NOT NULL DEFAULT 'none', speech_path TEXT,
  research_task_id INTEGER, reply_to INTEGER, feedback TEXT);
CREATE INDEX IF NOT EXISTS utterances_session ON utterances(room_session_id, seq);
CREATE INDEX IF NOT EXISTS utterances_user ON utterances(user, id);
CREATE TABLE IF NOT EXISTS role_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, room_session_id TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL, alias TEXT NOT NULL, engine_class TEXT NOT NULL DEFAULT 'local', at REAL NOT NULL,
  queue_ms INTEGER, ttft_ms INTEGER, total_ms INTEGER NOT NULL, prompt_tokens INTEGER NOT NULL DEFAULT 0,
  cached_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0, cost REAL,
  prefix_epoch INTEGER, purpose TEXT NOT NULL DEFAULT '', ok INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS role_calls_user ON role_calls(user, at);
CREATE TABLE IF NOT EXISTS alias_probes(
  alias TEXT PRIMARY KEY, cache_capable INTEGER NOT NULL, ttft_cold_ms INTEGER, ttft_warm_ms INTEGER,
  ttft_extended_ms INTEGER, cached_tokens INTEGER NOT NULL DEFAULT 0, probed_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS watch_settings(
  user TEXT PRIMARY KEY, json TEXT NOT NULL, updated_at REAL NOT NULL);
"""
