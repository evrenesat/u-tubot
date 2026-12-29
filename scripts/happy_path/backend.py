"""The real ai-backend of this checkout for the happy-path suite, with only its outside world replaced:
Stremio's HTTP and the ratings service of the films scores by fixtures.py, the editor model by the mock OpenAI server of the
backend tests, YouTube by `[youtube] offline`.

    uv run python scripts/happy_path/backend.py serve CONFIG.toml PORT
    uv run python scripts/happy_path/backend.py model PORT [DELAY_S]
"""
import re
import sys
from pathlib import Path

import uvicorn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "ai-backend"))


def cut_answer(system, user):
    ids = [int(n) for n in re.findall(r"^#(\d+) \[", user, re.M)] or [1]
    top = max(ids)
    if "Keep the highlights" in user:
        first_end = max(1, top * 20 // 100)
        second_start = max(2, first_end + 2)
        second_end = max(second_start, top * 85 // 100)
        # The happy-path film resumes at 1:00 (unit 9 of the 41 cues), so the Highlights cut drops that unit.
        return {"parts": [{"from": 1, "to": first_end, "label": "The opening"},
                          {"from": second_start, "to": second_end, "label": "The turn"}],
                "summary": "A short cut of the film.", "kept_s": 227}
    # about 70 % of the film, so a cut that must keep a minimum length (the Trailer) is accepted too
    return {"parts": [{"from": 1, "to": max(1, top * 45 // 100), "label": "The opening"},
                      {"from": max(2, top * 55 // 100), "to": max(2, top * 85 // 100), "label": "The turn"}],
            "summary": "A short cut of the film.", "kept_s": 210}


def serve(config, port):
    import os
    os.environ["UTUBOT_CONFIG"] = config
    # the ratings service needs a key of its own; the fixture transport below answers it, so the key is a fixture too
    os.environ.setdefault("UTUBOT_OMDB_API_KEY", "fixture-key")
    from utubot.app import create_app
    from utubot.config import load_config
    import fixtures

    async def public(host, port):
        return ["93.184.216.34"]

    app = create_app(load_config(), stremio_transport=fixtures.TRANSPORT, stremio_resolver=public)
    app.state.svc.film_ratings.transport = fixtures.TRANSPORT
    app.state.svc.film_ratings.resolver = public
    uvicorn.run(app, host="127.0.0.1", port=port, proxy_headers=False, log_level="warning")


def model(port, delay):
    from tests.mock_openai import MockOpenAI

    stub = MockOpenAI()
    stub.cut_answer = cut_answer
    stub.delay_s = delay
    uvicorn.run(stub.app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(sys.argv[2], int(sys.argv[3]))
    else:
        model(int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 3.0)
