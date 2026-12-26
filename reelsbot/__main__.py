"""python -m reelsbot make    the owner's own videos that are waiting, then one new reel
python -m reelsbot own     only the owner's own videos
python -m reelsbot last    save the newest finished reel to work/last
python -m reelsbot check   test the keys and show the channels the bot can see"""
import asyncio
import shutil
import sys
import traceback
from datetime import datetime, timedelta, timezone
from itertools import accumulate
from pathlib import Path

import anthropic
import requests
from telethon.errors import RPCError
from telethon.tl.functions.updates import GetDifferenceRequest
from telethon.utils import get_peer_id

from . import agents, design, instagram, media, render, state as store, telegram_io, voice
from .config import STATE_PATH, WORK_DIR, chat_ref, load_config, secret

MAX_COLLECT_ROUNDS = 5
OWN_VIDEOS_PER_RUN = 2
LISTEN_PER_RUN = 15
FEWEST_WORDS = 8  # less speech than this is not a talk
INVITATION_SECONDS = 2.8  # added after the speech in the owner's own videos


class NoMaterials(Exception):
    """The channel holds nothing that suits this reel."""


class InstagramFailed(Exception):
    """The reel reached Telegram but not Instagram."""


REFERENCE_FAILED = "Референсті талдау шықпады, сондықтан видео әдеттегі стильде жасалады."
OWN_FAILED = "Өзіңіз сөйлеген видеоны монтаждау шықпады. "
OWN_AGAIN = "Бот келесі уақытта тағы бір рет көреді."
OWN_GIVEN_UP = "Дауыс анық естілетінін тексеріп, видеоны қайта жіберіңіз."
NOTICES = {
    NoMaterials: "Материал каналында жарамды видео немесе фото табылмады. Материал салыңыз.",
    InstagramFailed: "Жоғарыдағы видео Instagram-ға өзі шықпады. Instagram-ды тексеріп, қажет болса қолмен жүктеңіз.",
}


def full_caption(script: agents.Script | agents.SpeechCut, contacts: str) -> str:
    tags = " ".join("#" + t.lstrip("#").replace(" ", "") for t in script.hashtags)
    return "\n\n".join(filter(None, [script.caption, contacts, tags]))


async def telegram():
    return await telegram_io.connect(int(secret("TELEGRAM_API_ID")), secret("TELEGRAM_API_HASH"),
                                     secret("TELEGRAM_BOT_TOKEN"))


async def collect(client, claude, source, state: dict, config: dict, city: str, work: Path) -> list[dict]:
    """Download the next materials, leaving out what cannot or must not be published."""
    count = config["telegram"]["materials_per_video"]
    max_bytes = config["telegram"]["max_file_mb"] * 1024 * 1024
    ready: list[dict] = []
    tried: set[int] = set()
    for _ in range(MAX_COLLECT_ROUNDS):
        fresh = store.choose_materials(state, count - len(ready), max_bytes, city,
                                       config["content"]["city_names"], tried)
        if not fresh:
            break
        loaded = []
        for entry in fresh:
            tried.add(entry["id"])
            path = await telegram_io.download(client, source, entry, work / "source")
            try:
                if path is None:
                    raise media.Unusable("the post was deleted")
                loaded.append(media.prepare(entry, path, work))
            except media.Unusable as error:
                print(f"Skipping material {entry['id']}: {error}")
                entry["broken"] = True
        unseen = [m for m in loaded if not m.get("approved")]
        verdicts = agents.review_footage(claude, config, unseen) if unseen else {}
        for item in loaded:
            entry = state["materials"][str(item["id"])]
            verdict = verdicts.get(item["id"])
            if verdict and verdict.usable:
                entry["approved"] = True
            elif verdict:
                print(f"Rejected material {item['id']}: {verdict.reason}")
                entry["broken"] = True
            if entry.get("approved"):
                ready.append(item)
        if len(ready) >= count:
            break
    return ready


def plan(claude, config: dict, lines: list[str], times: list, total: float, materials: list[dict],
         shots_fixed: bool = False, style: dict | None = None) -> agents.EditPlan:
    """The editor's shots and cards, or an empty plan if the editor gives no answer."""
    try:
        return agents.plan_edit(claude, config, lines, times, total, materials, shots_fixed, style)
    except (RuntimeError, anthropic.APIError) as error:
        print(f"Editor agent failed, using an even cut: {error}")
        return agents.EditPlan(shots=[], phrases=[], cards=[])


async def compose(claude, config: dict, state: dict, graphics: dict, words: list[dict], footage: Path,
                  voice_file: Path, work: Path, style: dict | None) -> tuple[Path, str]:
    """Design the graphics and put everything together. Returns the reel and the design idea."""
    ideas = [r["design"] for r in [*state["reels"], *state.get("own_reels", [])] if r.get("design")]
    idea, code = await design.create(claude, config, graphics, footage, work, ideas[-12:], style)
    layer, effects = await design.draw(graphics, code, work)
    ass = None if layer else design.plain_subtitles(graphics, words)
    return render.finish(footage, voice_file, graphics["total"], work, layer, effects, ass), idea


def publish(config: dict, state: dict, record: dict, reel: Path, caption: str) -> None:
    if not config["instagram"]["enabled"]:
        return
    try:
        record["instagram_id"] = instagram.publish_reel(
            secret("INSTAGRAM_USER_ID"), secret("INSTAGRAM_TOKEN"), reel, caption,
            config["instagram"]["ai_label"] and "lines" in record)  # the owner's own voice is no AI voice
    except (Exception, SystemExit) as error:
        raise InstagramFailed(str(error)) from error
    store.save(STATE_PATH, state)
    print("Published on Instagram")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


async def reference(client, claude, source, output, config: dict, state: dict, work: Path) -> dict | None:
    """The style of the reference that waits for a reel. A bad one is reported and the reel goes on without it."""
    entry = store.next_reference(state, config["telegram"]["max_file_mb"] * 1024 * 1024)
    if entry is None:
        return None
    try:
        path = await telegram_io.download(client, source, entry, work / "reference")
        if path is None:
            entry["broken"] = True
            return None
        item = media.prepare(entry, path, work / "reference")
        sheets = media.reference_sheets(item, work / "reference")
        moving = item["kind"] == "video"
        notes = agents.study_reference(claude, config, sheets, item["duration"] if moving else 0,
                                       media.count_cuts(item["path"]) if moving else 0)
    except (media.Unusable, RuntimeError, anthropic.APIError) as error:
        print(f"Reference {entry['id']} could not be used: {error}")
        entry["broken"] = isinstance(error, media.Unusable)
        await telegram_io.say(client, output, REFERENCE_FAILED)
        return None
    print(f"Following reference {entry['id']}: {notes.mood}")
    return {"id": entry["id"], "sheets": sheets, "notes": notes}


def followed(state: dict, record: dict, style: dict | None) -> None:
    if style:
        record["reference"] = style["id"]
        state["materials"][str(style["id"])]["done"] = True


async def make_reel(client, claude, source, output, config: dict, state: dict, work: Path) -> None:
    ready = store.cities_with_material(state, config["telegram"]["max_file_mb"] * 1024 * 1024,
                                       config["content"]["city_names"])
    fmt = store.next_format(state, config["content"], ready)
    print(f"Making: {fmt}")
    materials = await collect(client, claude, source, state, config, fmt["city"], work)
    if not materials:
        raise NoMaterials
    style = await reference(client, claude, source, output, config, state, work)

    script = agents.write_script(claude, config, fmt, materials, state["reels"], style)
    voice_file, voice_seconds, words = voice.speak(
        secret("ELEVENLABS_API_KEY"), config["voices"][fmt["language"]], config["tts_model"], fmt["language"],
        script.lines, fmt["seconds"], work)
    total = voice_seconds + render.TAIL
    times = voice.line_times(script.lines, words)
    edit = plan(claude, config, script.lines, times, total, materials, style=style)
    by_id = {m["id"]: m for m in materials}
    shots = render.fit_shots([shot.model_dump() for shot in edit.shots], by_id, total)
    footage = render.render_footage(shots, by_id, work)
    graphics = design.build_reel(config, fmt["language"], fmt["city"], script.hook_title, words, edit.cards, times,
                                 list(accumulate(s["seconds"] for s in shots)), times[-1][0], total,
                                 " ".join(script.lines), edit.phrases, bool(style))
    reel, idea = await compose(claude, config, state, graphics, words, footage, voice_file, work, style)

    caption = full_caption(script, graphics["cta"]["contacts"])
    await telegram_io.send_reel(client, output, reel, caption, total)
    record = {**fmt, "topic": script.topic, "hook": script.hook_title, "lines": script.lines, "design": idea,
              "made_at": now()}
    followed(state, record, style)
    store.record_reel(state, record, [s["material_id"] for s in shots])
    store.save(STATE_PATH, state)
    print("Sent to Telegram")
    publish(config, state, record, reel, caption)


async def listen(client, claude, source, config: dict, state: dict, work: Path) -> None:
    """Find the new videos in which someone speaks to viewers. They are edited with their own sound."""
    for entry in store.unheard(state, config["telegram"]["max_file_mb"] * 1024 * 1024)[:LISTEN_PER_RUN]:
        path = await telegram_io.download(client, source, entry, work)
        try:
            if path is None:
                raise media.Unusable("the post was deleted")
            item = media.prepare(entry, path, work)
        except media.Unusable as error:
            print(f"Skipping material {entry['id']}: {error}")
            entry["broken"] = True
            continue
        words = voice.transcribe(secret("ELEVENLABS_API_KEY"), path, work)[1] if item["has_sound"] else []
        entry["own_voice"] = len(words) >= FEWEST_WORDS and agents.speaks_to_viewers(claude, config, item, words)
        entry["heard"] = True
        path.unlink()
        store.save(STATE_PATH, state)
        print(f"Video {entry['id']}: {'a talk' if entry['own_voice'] else 'footage'}, {len(words)} words")


async def make_own(client, claude, source, output, config: dict, state: dict, posts: list[dict], work: Path) -> None:
    """Edit a video the owner speaks in, or an album of them as one video. Their voice stays."""
    clips = []
    for entry in posts:
        path = await telegram_io.download(client, source, entry, work / "source")
        if path is None:
            raise media.Unusable("the post was deleted")
        clips.append(media.prepare(entry, path, work))
    joined = {"id": 0, "kind": "video", "caption": "", "path": render.join_clips(clips, work)}
    joined["duration"] = media.probe(joined["path"])["duration"]
    joined["frames"] = media.preview_frames(joined, work)

    language, words = voice.transcribe(secret("ELEVENLABS_API_KEY"), joined["path"], work)
    if len(words) < 3:
        raise media.Unusable("no speech was heard")
    cut = agents.cut_speech(claude, config, words)
    pieces, kept = voice.keep_ranges(words, [(r.first, r.last) for r in cut.ranges],
                                               joined["duration"], render.FPS)
    if not kept:
        raise RuntimeError("The cut kept no words")
    voice_file = voice.cut_audio(joined["path"], pieces, work / "voice.wav")
    speech = sum(seconds for _, seconds in pieces)
    total = speech + INVITATION_SECONDS
    # Framing alternates between two sizes, so the joins look like a change of camera.
    shots = [{"material_id": 0, "start": start, "seconds": seconds, "fit": "crop", "motion": "none",
              "zoom": 1.07 if i % 2 else 1.0} for i, (start, seconds) in enumerate(pieces)]
    shots[-1]["seconds"] += INVITATION_SECONDS
    footage = render.render_footage(shots, {0: joined}, work)

    style = await reference(client, claude, source, output, config, state, work)
    lines, times = voice.sentences(kept)
    edit = plan(claude, config, lines, times, total, [joined], shots_fixed=True, style=style)
    named = store.cities_in(" ".join(p["caption"] for p in posts), config["content"]["city_names"])
    city = named.pop() if len(named) == 1 else store.ALL_CITIES
    graphics = design.build_reel(config, language, city, cut.hook_title, kept, edit.cards, times, [], speech, total,
                                 " ".join(lines), edit.phrases, bool(style))
    reel, idea = await compose(claude, config, state, graphics, kept, footage, voice_file, work, style)

    caption = full_caption(cut, graphics["cta"]["contacts"])
    await telegram_io.send_reel(client, output, reel, caption, total)
    for entry in posts:
        entry["done"] = True
    record = {"posts": [p["id"] for p in posts], "topic": cut.topic, "design": idea, "made_at": now()}
    followed(state, record, style)
    state.setdefault("own_reels", []).append(record)
    store.save(STATE_PATH, state)
    print("Sent the owner's video to Telegram")
    publish(config, state, record, reel, caption)


def fresh_folder(name: str) -> Path:
    folder = WORK_DIR / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    return folder


async def own() -> None:
    await make(daily=False)


async def make(daily: bool = True) -> None:
    config = load_config()
    state = store.load(STATE_PATH)
    source = chat_ref(secret("SOURCE_CHANNEL"))
    output = chat_ref(secret("OUTPUT_CHANNEL"))
    client = await telegram()
    failed = None

    async def attempt(work, notice: str) -> None:
        """One video. Its failure is reported and never stops the next one."""
        nonlocal failed
        try:
            await work
        except (Exception, SystemExit) as error:
            traceback.print_exception(error)
            failed = error
            store.save(STATE_PATH, state)
            await telegram_io.say(client, output, NOTICES.get(type(error), notice))

    try:
        claude = anthropic.Anthropic(api_key=secret("ANTHROPIC_API_KEY"))
        added = await telegram_io.index_channel(client, source, state)
        store.save(STATE_PATH, state)
        print(f"New materials: {added}, total: {len(state['materials'])}")
        await attempt(listen(client, claude, source, config, state, fresh_folder("listen")),
                      "Жаңа видеолардың дыбысын тексеру шықпады. Бот келесі уақытта қайта көреді.")
        for posts in store.own_voice_queue(state)[:OWN_VIDEOS_PER_RUN]:
            for entry in posts:
                entry["attempts"] = entry.get("attempts", 0) + 1
            again = posts[0]["attempts"] < store.OWN_VOICE_ATTEMPTS
            await attempt(make_own(client, claude, source, output, config, state, posts, fresh_folder("own")),
                          OWN_FAILED + (OWN_AGAIN if again else OWN_GIVEN_UP))
        if daily:
            await attempt(make_reel(client, claude, source, output, config, state, fresh_folder("reel")),
                          "Бұл жолы видео шықпады. Бот келесі уақытта қайта жасап көреді.")
    finally:
        await client.disconnect()
    if failed:
        raise failed  # so that the run shows as failed on GitHub


async def last() -> None:
    """Save the newest reel of the output channel to work/last, so that it can be looked at."""
    client = await telegram()
    try:
        output, found, empty = chat_ref(secret("OUTPUT_CHANNEL")), None, 0
        start = 1
        while empty < 3:
            posts = [m for m in await client.get_messages(output, ids=list(range(start, start + telegram_io.BATCH))) if m]
            found = next((m for m in reversed(posts) if m.video), found)
            empty = 0 if posts else empty + 1
            start += telegram_io.BATCH
        if found is None:
            print("No reel in the channel yet")
            return
        await client.download_media(found, file=str(fresh_folder("last") / "reel.mp4"))
        print(f"Saved post {found.id} from {found.date}")
    finally:
        await client.disconnect()


async def check() -> None:
    token = secret("TELEGRAM_BOT_TOKEN")
    updates = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30,
                           params={"allowed_updates": '["my_chat_member","channel_post"]'}).json()
    seen = {}
    for update in updates.get("result", []):
        chat = (update.get("my_chat_member") or update.get("channel_post") or {}).get("chat")
        if chat:
            seen[chat["id"]] = chat.get("title")

    client = await telegram()
    try:
        # Posts made before the bot first asked for updates are only in the full history of updates.
        try:
            missed = await client(GetDifferenceRequest(
                pts=1, date=datetime.now(timezone.utc) - timedelta(days=30), qts=0))
            for chat in getattr(missed, "chats", []):
                seen.setdefault(get_peer_id(chat), chat.title)
        except RPCError as error:
            print("Update history:", error)
        print("Channels the bot has seen:", seen or "none")
        print("Telegram bot: OK,", (await client.get_me()).username)
        for name in ("SOURCE_CHANNEL", "OUTPUT_CHANNEL"):
            try:
                print(f"{name}: OK,", (await client.get_entity(chat_ref(secret(name)))).title)
            except (SystemExit, Exception) as error:
                print(f"{name}: FAILED, {error}")
    finally:
        await client.disconnect()

    try:
        # A real, tiny request: listing models works even with an empty balance.
        anthropic.Anthropic(api_key=secret("ANTHROPIC_API_KEY")).messages.create(
            model=load_config()["claude_model"], max_tokens=50, messages=[{"role": "user", "content": "Say OK."}])
        print("Claude: OK")
    except (SystemExit, anthropic.APIError) as error:
        print(f"Claude: FAILED, {error}")
    try:
        user = requests.get("https://api.elevenlabs.io/v1/user/subscription", timeout=30,
                            headers={"xi-api-key": secret("ELEVENLABS_API_KEY")})
        info = user.json()
        print("ElevenLabs:", f"OK, plan {info.get('tier')}, {info.get('character_count')} of "
              f"{info.get('character_limit')} used" if user.ok else f"FAILED, {user.text[:200]}")
        config = load_config()
        for language, chosen in config["voices"].items():
            # A plan can be valid and still not allow the chosen voice.
            spoken = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{chosen}", timeout=60,
                                   headers={"xi-api-key": secret("ELEVENLABS_API_KEY")},
                                   json={"text": "OK.", "model_id": config["tts_model"]})
            print(f"Voice {language}:", "OK" if spoken.ok else f"FAILED, {spoken.text[:200]}")
    except SystemExit as error:
        print(f"ElevenLabs: FAILED, {error}")


if __name__ == "__main__":
    commands = {"make": make, "own": own, "last": last, "check": check}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    asyncio.run(commands[sys.argv[1]]())
