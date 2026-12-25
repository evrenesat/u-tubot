"""The server and the TV name the same Real-Debrid hosts: a host in one list and not the other would leave one client direct."""

from __future__ import annotations

import re
from pathlib import Path

from utubot import urlguard

ROOT = Path(__file__).resolve().parents[2]
TV_PROXY = (
    ROOT / "common/src/main/java/com/liskovsoft/smartyoutubetv2/common/utubot/UtubotRdProxy.java"
)
DECLARATION = re.compile(r"RD_HOST_SUFFIXES\s*=\s*\{([^}]*)\}")


def tv_hosts() -> set[str]:
    found = DECLARATION.search(TV_PROXY.read_text())
    assert found, "the TV's RD_HOST_SUFFIXES declaration was not found"
    return set(re.findall(r'"([^"]+)"', found.group(1)))


def test_the_tv_declaration_is_found():
    assert tv_hosts()


def test_the_server_and_the_tv_name_the_same_real_debrid_hosts():
    assert tv_hosts() == set(urlguard.RD_HOST_SUFFIXES)
