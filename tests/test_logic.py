import asyncio
from types import SimpleNamespace

import pytest
from PIL import Image

from reelsbot import agents, config, design, media, render, state as store, telegram_io, voice
from reelsbot.config import chat_ref, load_config

NAMES = load_config()["content"]["city_names"]


def material(i, kind="video", caption="", uses=0, last=0, size=10):
    return {"id": i, "kind": kind, "size": size, "duration": 5.0, "caption": caption,
            "uses": uses, "last_reel": last, "heard": True}


def state_with(*items):
    return {"last_message_id": 0, "materials": {str(m["id"]): m for m in items}, "reels": []}


def test_rotation_covers_every_city_in_both_languages():
    content = load_config()["content"]
    state = state_with()
    for _ in range(60):
        state["reels"].append(store.next_format(state, content, set(content["cities"])))
    reels = state["reels"]
    assert [r["language"] for r in reels[:4]] == ["kk", "ru", "kk", "ru"]
    for language in content["languages"]:
        mine = [r for r in reels if r["language"] == language]
        for key, options in (("city", content["cities"] + ["all"]), ("rubric", content["rubrics"]),
                             ("seconds", content["durations"])):
            counts = [sum(r[key] == o for r in mine) for o in options]
            assert max(counts) - min(counts) <= 1, (language, key, counts)


def test_city_captions_filter_material():
    state = state_with(material(1, caption="Атыраудағы аула"), material(2, caption="Уральск, двор"),
                       material(3), material(4, caption="Оралдағы жұмыс"))
    pick = lambda city: {m["id"] for m in store.choose_materials(state, 9, 99, city, NAMES)}
    assert pick("Атырау") == {1, 3}
    assert pick("Орал") == {2, 3, 4}
    assert pick("all") == {1, 2, 3, 4}


def test_no_city_caption_means_a_reel_for_all_cities():
    content = load_config()["content"]
    state = state_with(material(1), material(2, caption="Алматы", uses=9))
    for _ in range(6):
        ready = store.cities_with_material(state, 99, NAMES)
        state["reels"].append(store.next_format(state, content, ready))
    assert {r["city"] for r in state["reels"]} == {"Алматы", "all"}
    assert [m["id"] for m in store.choose_materials(state, 9, 99, "Алматы", NAMES)] == [2, 1]
    state["materials"].pop("2")
    ready = store.cities_with_material(state, 99, NAMES)
    assert store.next_format(state, content, ready)["city"] == "all"


def test_least_used_material_first_and_oversize_skipped():
    state = state_with(material(1, uses=2, last=5), material(2, uses=1, last=4),
                       material(3, uses=1, last=2), material(4, size=1000))
    assert [m["id"] for m in store.choose_materials(state, 3, 99, "all", NAMES)] == [3, 2, 1]


def test_shots_are_possible_and_fill_the_reel():
    materials = {1: material(1), 2: material(2, "photo"), 3: {**material(3), "duration": 1.2}}
    wanted = [dict(material_id=1, start=4.5, seconds=3, fit="crop", motion="none"),
              dict(material_id=99, start=0, seconds=3, fit="crop", motion="none"),
              dict(material_id=3, start=0, seconds=9, fit="crop", motion="none"),
              dict(material_id=2, start=7, seconds=0.1, fit="crop", motion="zoom_in")]
    for shots_in in (wanted, []):
        shots = render.fit_shots(shots_in, materials, 21.37)
        assert sum(s["seconds"] for s in shots) == pytest.approx(21.37, abs=0.02)
        for s in shots:
            if materials[s["material_id"]]["kind"] == "video":
                assert 0 <= s["start"]
                assert s["start"] + s["seconds"] <= materials[s["material_id"]]["duration"] + 1e-6


def test_words_and_line_times():
    text = "Сәлем, дос! Бұл — брусчатка."
    alignment = {"characters": list(text),
                 "character_start_times_seconds": [i * 0.1 for i in range(len(text))],
                 "character_end_times_seconds": [i * 0.1 + 0.1 for i in range(len(text))]}
    words = voice.words_from_alignment(alignment)
    assert [w["text"] for w in words] == ["Сәлем,", "дос!", "Бұл —", "брусчатка."]
    times = voice.line_times(["Сәлем, дос!", "Бұл — брусчатка."], words)
    assert times[0][0] == 0 and times[1][0] == pytest.approx(1.2)
    assert times[1][1] == pytest.approx(len(text) * 0.1)


def test_tempo_is_limited():
    assert voice.tempo_for(20.5, 20) == 1.0
    assert voice.tempo_for(40, 20) == voice.FASTEST
    assert voice.tempo_for(10, 20) == voice.SLOWEST


def test_chat_ref():
    assert chat_ref(" -1001234 ") == -1001234
    assert chat_ref("@kanal") == "@kanal"


class Channel:
    def __init__(self, posts):
        self.posts = posts

    async def get_messages(self, _, ids):
        return [self.posts.get(i) for i in ids]


def post(i, caption="", album=None):
    return SimpleNamespace(id=i, media=True, photo=True, document=None, sticker=None, voice=None,
                           raw_text=caption, grouped_id=album,
                           file=SimpleNamespace(mime_type="image/jpeg", size=5))


def test_index_reads_old_posts_gaps_and_albums():
    channel = Channel({1: post(1), 650: post(650, "Атырау", album=7), 651: post(651, album=7)})
    state = state_with()
    assert asyncio.run(telegram_io.index_channel(channel, None, state)) == 3
    assert state["last_message_id"] == 651
    assert state["materials"]["651"]["caption"] == "Атырау"
    channel.posts[652] = post(652)
    assert asyncio.run(telegram_io.index_channel(channel, None, state)) == 1


def test_own_voice_videos_are_queued_apart_and_albums_stay_together():
    def video(i, caption="", album=None):
        item = post(i, caption, album)
        item.photo, item.document, item.file.mime_type = None, SimpleNamespace(attributes=[]), "video/mp4"
        return item
    channel = Channel({1: video(1, album=5), 2: video(2, album=5), 3: video(3), 4: video(4), 5: video(5)})
    state = state_with()
    asyncio.run(telegram_io.index_channel(channel, None, state))
    assert [m["id"] for m in store.unheard(state, 99)] == [5, 4, 3, 2, 1]
    assert store.choose_materials(state, 9, 99, "all", NAMES) == []
    for i in "1234":
        state["materials"][i].update(heard=True, own_voice=i != "4")
    assert [[m["id"] for m in job] for job in store.own_voice_queue(state)] == [[1, 2], [3]]
    assert [m["id"] for m in store.choose_materials(state, 9, 99, "all", NAMES)] == [4]
    state["materials"]["3"]["attempts"] = store.OWN_VOICE_ATTEMPTS
    assert len(store.own_voice_queue(state)) == 1


def test_speech_cut_keeps_words_in_sync():
    words = [{"text": str(i), "start": 1.0 + i, "end": 1.4 + i} for i in range(6)]
    words[4]["start"], words[4]["end"] = 4.45, 4.8  # follows word 3 without a pause
    pieces, moved = voice.keep_ranges(words, [(0, 1), (3, 4), (4, 99)], 6.2, 30)
    assert [w["text"] for w in moved] == ["0", "1", "3", "4", "5"]
    now = 0
    for (start, seconds), group in zip(pieces, (moved[:1], moved[1:2], moved[2:4], moved[4:])):
        for word in group:
            assert start + word["start"] - now == pytest.approx(words[int(word["text"])]["start"], abs=0.001)
        now += seconds
    assert all(start + seconds <= 6.2 + 1e-6 for start, seconds in pieces)
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(moved, moved[1:]))


def test_contacts_name_the_cities_they_belong_to():
    brand = {"contacts": {"Атырау": "1", "Ақтөбе": "1", "Алматы": ""}, "cities_ru": {"Ақтөбе": "Актобе"}}
    assert design.contact_lines(brand, "ru", "Атырау") == "1"
    assert design.contact_lines(brand, "kk", "Алматы") == ""
    assert design.contact_lines(brand, "ru", "all") == "Атырау, Актобе: 1"


def card(first, last, kind="number", value="", items=()):
    return agents.Card(kind=kind, first_line=first, last_line=last, title="", value=value, note="", items=list(items))


def test_cards_with_unknown_figures_or_no_room_are_dropped():
    times = [(0, 3), (3, 6), (6, 9), (9, 12)]
    known = "Замер 10 000 теңге. Рассрочка 6 айдан 12 айға дейін"
    show = lambda *cards: [c["value"] or c["kind"] for c in design.cards_on_timeline(cards, times, 9, 2.8, known)]
    assert show(card(1, 1, value="10000 ₸"), card(2, 2, value="6-12 ай")) == ["10000 ₸"]
    assert show(card(1, 1, value="15%"), card(2, 2, "list", items=["бір"])) == []
    assert show(card(1, 2, value="12 ай"), card(2, 2, value="6 ай"), card(3, 3, value="6 ай")) == ["12 ай"]


def test_iphone_files_sent_as_documents_are_used(tmp_path):
    def document(name, mime):
        return SimpleNamespace(id=1, media=True, photo=None, document=SimpleNamespace(attributes=[]), sticker=None,
                               raw_text="", grouped_id=None, file=SimpleNamespace(mime_type=mime, size=5, name=name))
    assert telegram_io.describe(document("IMG_1.HEIC", "image/heic"))["kind"] == "photo"
    assert telegram_io.describe(document("IMG_1.HEIC", "application/octet-stream"))["kind"] == "photo"
    assert telegram_io.describe(document("IMG_2.MOV", "application/octet-stream"))["kind"] == "video"
    assert telegram_io.describe(document("price.pdf", "application/pdf")) is None

    source = tmp_path / "1.heic"
    Image.new("RGB", (64, 32), (200, 40, 40)).save(source)
    with Image.open(media.normalise_photo(source, tmp_path / "1.jpg")) as photo:
        assert (photo.format, photo.size) == ("JPEG", (64, 32))


def test_phrases_are_spoken_words_at_their_own_time():
    lines = ["Бірінші сөз.", "Банксыз рассрочка береміз.", "Бес жыл гарантия бар.", "Келіңіз!"]
    words = [{"text": w, "start": i * 1.0, "end": i + 0.8} for i, w in enumerate(" ".join(lines).split())]
    times = [(0, 2), (2, 5), (5, 9), (9, 10)]
    show = lambda phrases, cards=(): design.phrases_on_timeline(
        [agents.Phrase(line=n, text=t, act="none", shows="") for n, t in phrases], words, times, list(cards), 1.5, 9, " ".join(lines))
    result = show([(1, "банксыз рассрочка"), (2, "гарантия"), (2, "10 жыл гарантия"), (9, "сөз")])
    assert [(p["text"], p["from"]) for p in result] == [("Банксыз рассрочка", 1.9), ("Гарантия", 6.5 + 0.4)]
    assert result[0]["to"] <= result[1]["from"]
    assert show([(1, "рассрочка")], [{"from": 2, "to": 5}]) == []


def test_template_text_left_in_the_config_is_named(tmp_path, monkeypatch):
    assert config.unfilled({"brand": {"name": "ТОЛТЫРЫҢЫЗ", "facts": ["a", "ТОЛТЫРЫҢЫЗ: b"]},
                            "contacts": {"ТОЛТЫРЫҢЫЗ": "1"}}) == ["brand.name", "brand.facts", "contacts.ТОЛТЫРЫҢЫЗ"]
    path = tmp_path / "config.yaml"
    path.write_text('brand: {name: "ТОЛТЫРЫҢЫЗ"}', encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    with pytest.raises(SystemExit, match="brand.name"):
        load_config()


def test_the_business_reaches_every_prompt():
    prompts = [getattr(agents, name) for name in dir(agents) if name.endswith("_SYSTEM")]
    assert all("<<" not in agents.about(load_config(), p) for p in prompts)
    assert sum("a flower shop" in agents.about(load_config(), p) for p in prompts) == 5
