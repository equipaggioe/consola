"""The ports a VPS uses, which are open, and which are open unused.

The ports used are those its firewall lets in: canone's
`/etc/nftables.conf` and the `/etc/nftables.d/*.nft` of each piece
(`plataformas/despliegue.md` of canone, «Firewall»), read in the same
`ssh` as the RAM (`sysinfo.PROBE`): the files can be read without root,
the ruleset loaded cannot. A VPS with no such file uses what the repo
deploys (`used`). A port listens if `ss` says so off the loopback
(`sysinfo.parse_ports`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import override

from app.services import canone, fields
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP

# Coturn's relays, by UDP (`plantilla/infra/turn.nft` of canone): they
# open while a call lasts.
RELAYS = range(49152, 65536)
# The system's DHCP client, which listens for its lease: no service.
DHCP = frozenset({("udp", 68), ("udp", 546)})

# What each port of canone is for, untranslated: it is translated where
# it shows.
NAMES = {
    ("tcp", 22): "SSH",
    ("tcp", 80): "HTTP",
    ("tcp", 443): "HTTPS",
    ("udp", 443): "HTTP/3",
    ("tcp", 3478): "TURN",
    ("udp", 3478): "TURN",
    ("tcp", 25): QT_TRANSLATE_NOOP("vps_ports", "correo"),
    ("udp", 51820): QT_TRANSLATE_NOOP("vps_ports", "túnel del journal"),
    ("tcp", 19532): QT_TRANSLATE_NOOP("vps_ports", "receptor del journal"),
}


@dataclass(frozen=True, order=True)
class Port:
    """A port and its protocol: «443/tcp»."""

    number: int
    protocol: str

    @property
    def dhcp(self) -> bool:
        """Return whether it is the system's DHCP client."""
        return (self.protocol, self.number) in DHCP

    @property
    def what(self) -> str:
        """Return what it is for, untranslated, or nothing."""
        return NAMES.get((self.protocol, self.number), "")

    @override
    def __str__(self) -> str:
        """Return «443/tcp»."""
        return f"{self.number}/{self.protocol}"


@dataclass(frozen=True)
class Opening:
    """What a rule of the firewall lets in: a port, or a range."""

    protocol: str
    first: int
    last: int

    def admits(self, port: Port) -> bool:
        """Return whether `port` comes in by this rule."""
        return port.protocol == self.protocol and self.first <= port.number <= self.last

    @override
    def __str__(self) -> str:
        """Return «443/udp» or «49152-65535/udp»."""
        if self.first == self.last:
            return f"{self.first}/{self.protocol}"
        return f"{self.first}-{self.last}/{self.protocol}"


@dataclass(frozen=True)
class Firewall:
    """The VPS's firewall: whether it runs, and what its files let in.

    No `openings` is no file of canone's firewall.
    """

    active: bool
    openings: tuple[Opening, ...]

    def admits(self, port: Port) -> bool:
        """Return whether a rule lets `port` in."""
        return any(opening.admits(port) for opening in self.openings)


# `tcp dport { 22, 80, 443 } accept`, `udp dport 443 accept`
_RULE = re.compile(r"\b(tcp|udp)\s+dport\s+(\{[^}]*\}|\S+)")


def parse_firewall(lines: Iterable[str]) -> Firewall | None:
    """Read `systemctl is-active nftables` and then the rules' files.

    Only the rules that accept: the one of TURN that drops some
    addresses lets nothing in. With no line, `None`: it did not answer.
    """
    rows = [line.strip() for line in lines]
    if not rows:
        return None
    openings: list[Opening] = []
    for line in rows[1:]:
        if line.startswith("#") or not line.endswith("accept"):
            continue
        found = _RULE.search(line)
        if found is None:
            continue
        for value in found.group(2).strip("{}").split(","):
            first, _, last = value.strip().partition("-")
            if first.isdigit() and (not last or last.isdigit()):
                openings.append(Opening(found.group(1), int(first), int(last or first)))
    return Firewall(rows[0] == "active", tuple(openings))


BASE = (Port(22, "tcp"), Port(80, "tcp"), Port(443, "tcp"), Port(443, "udp"))


def _app(root: Path) -> str:
    """Return canone's `<app>`, or nothing if origin does not say it."""
    try:
        return canone.origin(root)[1]
    except (TaskError, OSError):
        return ""


def used(root: Path, config: Config) -> tuple[Port, ...]:
    """Return the ports the repo's VPS uses, by what the repo deploys.

    For a VPS with no file of canone's firewall: those `install.py`
    would open for it. TURN by `turn_secret`, mail by `mail_secret` of
    its `Settings`, and the journal's tunnel and receiver if it is
    Equipaggio (`canone.calls`, `canone.mail_host`, `canone.central`).
    """
    declared = set(fields.settings_fields(root / config.get("SERVER_DIR")))
    found = list(BASE)
    if fields.TURN in declared:
        found += [Port(3478, "tcp"), Port(3478, "udp")]
    if fields.MAIL in declared:
        found.append(Port(25, "tcp"))
    if canone.central(_app(root)):
        found += [Port(51820, "udp"), Port(19532, "tcp")]
    return tuple(found)


@dataclass(frozen=True)
class Report:
    """The ports used, each open or not, and those open unused.

    `uses` is each port used and whether it listens; `ranges`, the
    ranges the firewall lets in, which open while they are used
    (Coturn's relays). `unused` is each port that listens and is not
    used, and whether the firewall stops it. `system` is the DHCP
    client. `firewall` is None with no file of canone's firewall.
    """

    uses: tuple[tuple[Port, bool], ...]
    ranges: tuple[Opening, ...]
    unused: tuple[tuple[Port, bool], ...]
    system: tuple[Port, ...]
    firewall: Firewall | None

    @property
    def open(self) -> int:
        """Return how many of the ports used are open."""
        return sum(1 for _, is_open in self.uses if is_open)

    @property
    def guarded(self) -> bool:
        """Return whether canone's firewall is there and running."""
        return self.firewall is not None and self.firewall.active

    @property
    def fine(self) -> bool:
        """Return whether all used are open and no other is."""
        return self.open == len(self.uses) and not self.unused and self.guarded


def report(
    listening: tuple[Port, ...], firewall: Firewall | None, repo: tuple[Port, ...]
) -> Report:
    """Return which ports used are open, and what else listens.

    The ports used are those the firewall's files let in; with none,
    `repo`, those the repo deploys. A range of the firewall is not
    checked port by port: it opens while it is used.
    """
    configured = firewall if firewall is not None and firewall.openings else None
    if configured is not None:
        mine = [
            Port(opening.first, opening.protocol)
            for opening in configured.openings
            if opening.first == opening.last
        ]
        ranges = tuple(o for o in configured.openings if o.first != o.last)
    else:
        mine, ranges = list(repo), ()
    uses = tuple(dict.fromkeys(mine))
    now = set(listening)
    unused = tuple(
        (port, configured is not None and configured.active and not configured.admits(port))
        for port in listening
        if port not in uses and not port.dhcp and not any(r.admits(port) for r in ranges)
    )
    return Report(
        tuple((port, port in now) for port in uses),
        ranges,
        unused,
        tuple(port for port in listening if port.dhcp),
        configured,
    )
