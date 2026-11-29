## 2026-11-29 (speech: long WAV recordings are cut and joined, #379 part 1)

- `[speech] long_record_s` (120) is announced as `speech_long_s` in `GET /v1/me` for the TV's describe-a-cut recording. `SpeechService.transcribe` splits a 16-bit PCM WAV longer than `[speech] chunk_s` (45) at the quietest 100 ms window in the last 5 s of each piece, transcribes the pieces one after the other and joins the text with spaces; other formats go through whole as before. `max_upload_bytes` default 8 MiB.
- Tests in `tests/test_speech.py`; `docs/server.md`, `ai/CONTRACT.md`, `config.example.toml` updated.

## 2026-11-29 (sync-github: lagging release list + pruning, #366)

## 2026-11-29 (film id: one key spelling, legacy ids, the refusal names the expected id, #378)

- Cause: `film_source` stripped the release key before hashing, the TV did not (and the Java and Python spellings of whitespace, Unicode form and broken surrogates differ), so a decorated add-on title gave two ids and `check_film_meta` answered 400.
- `films.normalize_release_key` (NFC, runs of an explicit whitespace set to one space, trim, lone surrogate to U+FFFD) is now the key every film id and stored `release_key` uses; the TV does the same. Shared vectors: `ai/film_id_vectors.json` (`tests/test_film_id_vectors.py`; `UtubotFilmIdVectorsTest` on the TV).
- `check_film_meta` accepts the canonical id and the ids older builds derived (`legacy_film_video_ids`: key stripped, key raw), and returns the id to use: a release whose facts are stored under an old id keeps it, so its cuts stay reachable (lookup by source key + release key through the stored facts). A refused id answers `... (got X, expected Y)`.
- Known gap: `PUT /v1/videos/{id}/cut-choice` has no film facts, so for a release stored under an old id whose key has inner odd whitespace the choice is saved under the canonical id.

