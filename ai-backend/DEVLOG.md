## 2026-11-29 (film id: one key spelling, legacy ids, the refusal names the expected id, #378)

- Cause: `film_source` stripped the release key before hashing, the TV did not (and the Java and Python spellings of whitespace, Unicode form and broken surrogates differ), so a decorated add-on title gave two ids and `check_film_meta` answered 400.
- `films.normalize_release_key` (NFC, runs of an explicit whitespace set to one space, trim, lone surrogate to U+FFFD) is now the key every film id and stored `release_key` uses; the TV does the same. Shared vectors: `ai/film_id_vectors.json` (`tests/test_film_id_vectors.py`; `UtubotFilmIdVectorsTest` on the TV).
- `check_film_meta` accepts the canonical id and the ids older builds derived (`legacy_film_video_ids`: key stripped, key raw), and returns the id to use: a release whose facts are stored under an old id keeps it, so its cuts stay reachable (lookup by source key + release key through the stored facts). A refused id answers `... (got X, expected Y)`.
- Known gap: `PUT /v1/videos/{id}/cut-choice` has no film facts, so for a release stored under an old id whose key has inner odd whitespace the choice is saved under the canonical id.

