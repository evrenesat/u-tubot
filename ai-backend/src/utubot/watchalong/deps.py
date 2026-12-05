"""The parts every watch-along piece shares."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from ..config import Config
from ..db import Database
from .budget import Budget
from .context import ContextStore
from .engine import Engine
from .personas import PersonaStore
from .probe import Prober
from .roles import Roles
from .settings import WatchSettings
from .store import Utterances
from .voices import SpeechFiles, VoiceEngine


@dataclass
class Deps:
    cfg: Config
    db: Database
    ctx: ContextStore
    personas: PersonaStore
    roles: Roles
    engine: Engine
    budget: Budget
    settings: WatchSettings
    prober: Prober
    utter: Utterances
    voice: VoiceEngine
    speech_files: SpeechFiles
    screens: Any
    frames: Any
    transcripts: Any
    sources: Any
    research: Any
    jobs_focus: Any = None
    jobs_active: Any = None
    parts: Any = None
    changed: Any = lambda: None
    clock: Any = time.time

    def now(self) -> float:
        return self.clock()
