from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from typing import Optional

import discord


@dataclass(frozen=True)
class TestConfig:
    discord_token: str
    flag_file: str
    message_when_occupied: str
    poll_seconds: float


def load_test_config(path: str) -> TestConfig:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    token = str(raw.get("discord_token", "")).strip()
    if not token:
        raise ValueError("config: discord_token is required")

    flag_file = str(raw.get("flag_file", "occupied.flag")).strip() or "occupied.flag"
    # Posting is intentionally not used in this test. Keep the field for backwards compatibility.
    message = str(raw.get("message_when_occupied", "在室になりました")).strip() or "在室になりました"
    poll_seconds = float(raw.get("poll_seconds", 2.0))
    if poll_seconds <= 0:
        poll_seconds = 2.0

    return TestConfig(
        discord_token=token,
        flag_file=flag_file,
        message_when_occupied=message,
        poll_seconds=poll_seconds,
    )


def read_occupied(flag_file: str) -> bool:
    try:
        with open(flag_file, "r", encoding="utf-8") as f:
            v = f.read().strip()
        return v in ("1", "true", "True", "yes", "YES", "on", "ON")
    except FileNotFoundError:
        return False


async def set_presence(client: discord.Client, occupied: bool) -> None:
    if occupied:
        activity = discord.Game(name="在室")
        await client.change_presence(status=discord.Status.online, activity=activity)
    else:
        # 「誰もいないときはオフラインっぽく」見せたい場合は invisible が一番近いです
        await client.change_presence(status=discord.Status.invisible, activity=None)


async def main() -> None:
    config_path = os.environ.get("ROOMBOT_TEST_CONFIG", "config.test.json")
    cfg = load_test_config(config_path)

    intents = discord.Intents.default()
    client = discord.Client(intents=intents)

    stop = asyncio.Event()

    async def watcher() -> None:
        await client.wait_until_ready()
        last_state: Optional[bool] = None
        while not stop.is_set():
            occupied = read_occupied(cfg.flag_file)
            if last_state is None or occupied != last_state:
                await set_presence(client, occupied)
                last_state = occupied
            await asyncio.sleep(cfg.poll_seconds)

    @client.event
    async def on_ready() -> None:
        # 起動直後は空室(=invisible)にしておく
        try:
            await set_presence(client, read_occupied(cfg.flag_file))
        except Exception:
            pass

    task = asyncio.create_task(watcher())
    try:
        await client.start(cfg.discord_token)
    finally:
        stop.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        try:
            await client.close()
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(main())
