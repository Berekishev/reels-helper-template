"""Telegram access over MTProto with a bot token.

The HTTP Bot API caps downloads at 20 MB and only shows posts made after the bot
joined. channels.getMessages is open to bots and has neither limit, so the bot
walks the channel by message id.
"""
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import MemorySession
from telethon.tl.types import DocumentAttributeVideo

BATCH = 100
PHOTO_TYPES = ("image/jpeg", "image/png", "image/webp", "image/heic", "image/heif")
PHOTO_ENDINGS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")
VIDEO_ENDINGS = (".mp4", ".mov", ".m4v")
EMPTY_BATCHES_TO_STOP = 10  # tolerates a run of 1000 deleted posts


async def connect(api_id: int, api_hash: str, bot_token: str) -> TelegramClient:
    client = TelegramClient(MemorySession(), api_id, api_hash)
    await client.start(bot_token=bot_token)
    return client


async def online(client) -> None:
    """The bot hangs up during long work: Telegram drops silent connections, and recovering from that is messy."""
    if not client.is_connected():
        await client.connect()


async def say(client, channel, text: str) -> None:
    await online(client)
    await client.send_message(channel, text)


def describe(message) -> dict | None:
    """Index entry for a message, or None when it carries no usable media."""
    if message is None or not message.media:
        return None
    file = message.file
    mime = (file.mime_type or "") if file else ""
    # Files sent as documents can arrive with a generic type, so the name decides then.
    name = (getattr(file, "name", None) or "").lower()
    if message.photo or mime in PHOTO_TYPES or name.endswith(PHOTO_ENDINGS):
        kind = "photo"
    elif (mime.startswith("video/") or name.endswith(VIDEO_ENDINGS)) and not message.sticker:
        kind = "video"
    else:
        return None
    duration = 0.0
    if message.document:
        for attribute in message.document.attributes:
            if isinstance(attribute, DocumentAttributeVideo):
                duration = float(attribute.duration)
    return {
        "id": message.id, "kind": kind, "size": file.size or 0, "duration": duration,
        "caption": (message.raw_text or "")[:600], "album": message.grouped_id, "uses": 0, "last_reel": 0,
    }


async def index_channel(client, channel, state: dict) -> int:
    """Add new posts to the index. Returns how many usable files were found."""
    empty = 0
    found = 0
    album_captions: dict[int, str] = {}
    album_entries: list[tuple[int, dict]] = []
    cursor = state["last_message_id"]
    while empty < EMPTY_BATCHES_TO_STOP:
        ids = list(range(cursor + 1, cursor + BATCH + 1))
        messages = await client.get_messages(channel, ids=ids)
        present = [m for m in messages if m is not None]
        for message in present:
            entry = describe(message)
            if entry:
                state["materials"][str(message.id)] = entry
                if message.grouped_id:
                    album_entries.append((message.grouped_id, entry))
                    if entry["caption"]:
                        album_captions[message.grouped_id] = entry["caption"]
                found += 1
        if present:
            # Only move past ids that exist, so later posts are never skipped.
            state["last_message_id"] = max(m.id for m in present)
            empty = 0
        else:
            empty += 1
        cursor += BATCH
    # Telegram keeps an album's caption on one of its items only.
    for album, entry in album_entries:
        entry["caption"] = entry["caption"] or album_captions.get(album, "")
    return found


async def download(client, channel, material: dict, folder: Path) -> Path | None:
    """None when the post was deleted or its file is gone."""
    folder.mkdir(parents=True, exist_ok=True)
    await online(client)
    message = await client.get_messages(channel, ids=material["id"])
    if message is None or not message.media:
        return None
    path = await client.download_media(message, file=str(folder / str(material["id"])))
    await client.disconnect()
    return Path(path) if path else None


async def send_reel(client, channel, video: Path, caption: str, seconds: float) -> None:
    await online(client)
    await client.send_file(
        channel, str(video), caption=caption[:1024], parse_mode=None, supports_streaming=True,
        attributes=[DocumentAttributeVideo(round(seconds), 1080, 1920, supports_streaming=True)],
    )
