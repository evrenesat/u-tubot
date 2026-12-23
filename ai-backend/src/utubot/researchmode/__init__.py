"""Research mode: answers about a video that are looked up on the open web, with sources
(`ai/RESEARCH_MODE_PLAN.md`, epic #161). Checkpoint 2 lands the search, fetch, extraction and caches,
without any model call; the pipeline that drives them comes with checkpoint 3.

The package is named `researchmode` because `utubot/research.py` and the `[research]` config section
belong to the phone research feature, which landed first. Everything is behind `[researchmode] enabled`
(default off): `SearchService.search` and `PageFetcher.fetch` both read it and answer a disabled
outcome when it is off, so the switch holds whatever calls them; the plan's rollback of this
checkpoint is that switch or reverting the pull request.
"""
