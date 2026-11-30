## 2026-11-30 (processed film facts, #393)

- `GET /v1/processed`: an item of a film release carries `film` (source key, release key, title and progress ids, type, name, season, episode, file name, stream size, poster, release length) from the facts the TV stated with the cut request; `processed.film_facts`. Nothing new is stored, YouTube items have none. Tests in `tests/test_processed.py`; contract in `../ai/CONTRACT.md`.

## 2026-11-29 (speech: long WAV recordings are cut and joined, #379 part 1)

- `[speech] long_record_s` (120) is announced as `speech_long_s` in `GET /v1/me` for the TV's describe-a-cut recording. `SpeechService.transcribe` splits a 16-bit PCM WAV longer than `[speech] chunk_s` (45) at the quietest 100 ms window in the last 5 s of each piece, transcribes the pieces one after the other and joins the text with spaces; other formats go through whole as before. `max_upload_bytes` default 8 MiB.
- Tests in `tests/test_speech.py`; `docs/server.md`, `ai/CONTRACT.md`, `config.example.toml` updated.
## 2026-11-29 (own cuts: one entry per described cut, rename, build several, #379 part 2)

- `GET /v1/own-cuts[?video_id=]`: without a video, one entry per description with its newest request; with a video, `cuts` (tried on it, with the state there) and `elsewhere` (descriptions of other titles that can be used on it). Entries carry name, prompt, state, request id, kept seconds, part count and the cut. `PUT /v1/own-cuts/{key}` renames (empty returns to the name from the first five words, table `cut_names`). `POST /v1/videos/{id}/own-cuts` `{keys}` queues several descriptions on a video; each keeps its own request, an identical active one is returned as it is, a refusal (queue cap) is reported per key.
- Key = SHA-1 of the lower-cased, whitespace-normalised description (12 hex).
- Tests in `tests/test_own_cuts.py`.

## 2026-11-29 (film id: one key spelling, legacy ids, the refusal names the expected id, #378)

- Cause: `film_source` stripped the release key before hashing, the TV did not (and the Java and Python spellings of whitespace, Unicode form and broken surrogates differ), so a decorated add-on title gave two ids and `check_film_meta` answered 400.
- `films.normalize_release_key` (NFC, runs of an explicit whitespace set to one space, trim, lone surrogate to U+FFFD) is now the key every film id and stored `release_key` uses; the TV does the same. Shared vectors: `ai/film_id_vectors.json` (`tests/test_film_id_vectors.py`; `UtubotFilmIdVectorsTest` on the TV).
- `check_film_meta` accepts the canonical id and the ids older builds derived (`legacy_film_video_ids`: key stripped, key raw), and returns the id to use: a release whose facts are stored under an old id keeps it, so its cuts stay reachable (lookup by source key + release key through the stored facts). A refused id answers `... (got X, expected Y)`.
- Known gap: `PUT /v1/videos/{id}/cut-choice` has no film facts, so for a release stored under an old id whose key has inner odd whitespace the choice is saved under the canonical id.

