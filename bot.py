from __future__ import annotations

import asyncio
import json
import os
import signal
import time
from dataclasses import dataclass
from typing import Dict, Optional

import discord

from nfc_reader import CardTouchEvent, run_reader_loop


@dataclass(frozen=True)
class AppConfig:
    discord_token: str
    channel_id: int
    presence_timeout_seconds: int
    users: Dict[str, str]  # idm_hex -> display name
    enable_posts: bool


def load_config(path: str) -> AppConfig:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    discord_token = str(raw.get("discord_token", "")).strip()
    if not discord_token:
        raise ValueError("config: discord_token is required")

    enable_posts = bool(raw.get("enable_posts", True))

    channel_id = int(raw.get("channel_id", 0))
    if enable_posts and channel_id <= 0:
        raise ValueError("config: channel_id must be a Discord channel ID when enable_posts=true")

    presence_timeout_seconds = int(raw.get("presence_timeout_seconds", 600))
    if presence_timeout_seconds <= 0:
        raise ValueError("config: presence_timeout_seconds must be > 0")

    users = raw.get("users", {}) or {}
    users_norm: Dict[str, str] = {}
    for k, v in users.items():
        key = str(k).strip().upper()
        name = str(v).strip()
        if key and name:
            users_norm[key] = name

    return AppConfig(
        discord_token=discord_token,
        channel_id=channel_id,
        presence_timeout_seconds=presence_timeout_seconds,
        users=users_norm,
        enable_posts=enable_posts,
    )


class RoomState:
    def __init__(self, timeout_seconds: int):
        self._timeout = timeout_seconds
        self._first_seen: Dict[str, float] = {}  # name -> first touch ts
        self._last_seen: Dict[str, float] = {}  # name -> last touch ts

    def touch(self, name: str, at: float) -> None:
        if name not in self._first_seen:
            self._first_seen[name] = at
        self._last_seen[name] = at

    def prune_and_get_present(self, now: Optional[float] = None) -> Dict[str, float]:
        if now is None:
            now = time.time()
        cutoff = now - self._timeout
        present_names = [k for k, v in self._last_seen.items() if v >= cutoff]
        self._last_seen = {k: self._last_seen[k] for k in present_names}
        self._first_seen = {k: self._first_seen.get(k, self._last_seen[k]) for k in present_names}

        # Return dict name -> first_seen, ordered by arrival time.
        ordered = sorted(self._first_seen.items(), key=lambda kv: kv[1])
        return dict(ordered)


def _surname_head_kanji(name: str) -> str:
    """Return the first character of the surname (or the name itself as fallback).

    Assumptions:
    - If the name contains whitespace, the first token is treated as surname.
    - We take the first Unicode character (works for Kanji).
    """

    s = (name or "").strip()
    if not s:
        return "?"
    surname = s.split()[0]
    return surname[0] if surname else "?"


def _build_presence_activity_name(
    present_ordered: Dict[str, float],
    *,
    prefix: str = "在室:",
    delimiter: str = "・",
    max_len: int = 128,
) -> str:
    """Build a Discord activity name within max_len.

    - Present members are appended in arrival order.
    - Each member is abbreviated to surname's first character.
    - If adding the next member would exceed max_len, stop.
    - When someone leaves, the next hidden member can appear naturally.
    """

    heads = [_surname_head_kanji(n) for n in present_ordered.keys()]
    base = prefix
    # Add a space after prefix if possible for readability
    if len(base) + 1 <= max_len:
        base = base + " "

    out = base
    first = True
    for h in heads:
        piece = h if first else (delimiter + h)
        if len(out) + len(piece) > max_len:
            break
        out += piece
        first = False

    return out.strip() if out.strip() else prefix


async def main() -> None:
    config_path = os.environ.get("ROOMBOT_CONFIG", "config.json")
    config = load_config(config_path)

    intents = discord.Intents.default()
    client = discord.Client(intents=intents)

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[CardTouchEvent] = asyncio.Queue()
    room = RoomState(timeout_seconds=config.presence_timeout_seconds)

    stop_event = asyncio.Event()

    def _reader_on_touch(evt: CardTouchEvent) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, evt)

    async def _presence_refresher() -> None:
        while not stop_event.is_set():
            await asyncio.sleep(5)
            await _update_presence(client, room)

    async def _event_consumer() -> None:
        await client.wait_until_ready()
        channel = None
        if config.enable_posts:
            channel = client.get_channel(config.channel_id)
            if channel is None:
                raise RuntimeError(
                    "Discord channel not found. "
                    "Check channel_id and bot permissions."
                )

        while not stop_event.is_set():
            evt = await queue.get()
            idm = evt.idm_hex
            name = config.users.get(idm)
            now = evt.touched_at

            if name is None:
                msg = f"未登録の学生証がタッチされました: IDm={idm}"
            else:
                room.touch(name, now)
                msg = f"学生証タッチ: {name} (IDm={idm})"

            if config.enable_posts and channel is not None:
                await channel.send(msg)
            await _update_presence(client, room)

    @client.event
    async def on_ready() -> None:
        await _update_presence(client, room)

    # Start NFC reader in a background thread (stoppable via stop_event)
    reader_task = asyncio.to_thread(
        run_reader_loop,
        _reader_on_touch,
        "usb",
        1.5,
        2.0,
        stop_event.is_set,
    )

    def _request_stop(*_args) -> None:
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_stop)
        except NotImplementedError:
            pass

    # Python 3.9+ compatible task management (avoid asyncio.TaskGroup)
    tasks = [
        asyncio.create_task(client.start(config.discord_token), name="discord-client"),
        asyncio.create_task(_event_consumer(), name="event-consumer"),
        asyncio.create_task(_presence_refresher(), name="presence-refresher"),
        asyncio.create_task(reader_task, name="nfc-reader"),
    ]

    try:
        await stop_event.wait()
    finally:
        for t in tasks:
            t.cancel()
        try:
            await client.close()
        except Exception:
            pass
        await asyncio.gather(*tasks, return_exceptions=True)


async def _update_presence(client: discord.Client, room: RoomState) -> None:
    present = room.prune_and_get_present()
    if not present:
        activity = discord.Game(name="空室")
    else:
        activity_name = _build_presence_activity_name(present)
        activity = discord.Game(name=activity_name)

    try:
        await client.change_presence(status=discord.Status.online, activity=activity)
    except Exception:
        # Presence update is best-effort
        return


if __name__ == "__main__":
    asyncio.run(main())
