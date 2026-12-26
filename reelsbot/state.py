"""What the bot remembers between runs: the material index and past reels."""
import json
import re
from pathlib import Path

ALL_CITIES = "all"
OWN_VOICE_ATTEMPTS = 2
EMPTY = {"last_message_id": 0, "materials": {}, "reels": []}


def load(path: Path) -> dict:
    if not path.exists():
        return json.loads(json.dumps(EMPTY))
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def cities_in(caption: str, city_names: dict) -> set[str]:
    words = re.findall(r"\w+", caption.lower())
    return {city for city, names in city_names.items()
            if any(word.startswith(name) for word in words for name in names)}


def is_reference(m: dict) -> bool:
    """A video by someone else, posted to show the style the next reel should have. It is never shown."""
    return re.search(r"\b(референс|reference)", m["caption"].lower()) is not None


def next_reference(state: dict, max_bytes: int) -> dict | None:
    """The oldest reference that no reel has followed yet."""
    waiting = [m for m in state["materials"].values()
               if is_reference(m) and m["size"] <= max_bytes and not m.get("broken") and not m.get("done")]
    return min(waiting, key=lambda m: m["id"], default=None)


def _usable(m: dict, max_bytes: int) -> bool:
    return (m["kind"] in ("video", "photo") and m["size"] <= max_bytes and not m.get("broken")
            and not m.get("own_voice") and not is_reference(m))


def unheard(state: dict, max_bytes: int) -> list[dict]:
    """Videos nobody has listened to yet, newest first. They are not used until that is done."""
    return sorted((m for m in state["materials"].values()
                   if m["kind"] == "video" and _usable(m, max_bytes) and not m.get("heard")),
                  key=lambda m: -m["id"])


def cities_with_material(state: dict, max_bytes: int, city_names: dict) -> set[str]:
    """Cities that some usable material is captioned for. Only they get reels of their own."""
    return {city for m in state["materials"].values() if _usable(m, max_bytes)
            for city in cities_in(m["caption"], city_names)}


def choose_materials(state: dict, count: int, max_bytes: int, city: str, city_names: dict,
                     skip: set[int] = frozenset()) -> list[dict]:
    """Material of the reel's own city first, then least used, longest unused, newest.

    Material captioned for some other city is left out. A reel for all cities takes anything.
    """
    ranked = []
    for m in state["materials"].values():
        named = cities_in(m["caption"], city_names)
        if m["kind"] == "video" and not m.get("heard"):
            continue
        if not _usable(m, max_bytes) or m["id"] in skip or (city != ALL_CITIES and named and city not in named):
            continue
        ranked.append((city != ALL_CITIES and not named, m["uses"], m["last_reel"], -m["id"], m))
    return [m for *_, m in sorted(ranked, key=lambda r: r[:4])][:count]


def own_voice_queue(state: dict) -> list[list[dict]]:
    """Videos in which someone speaks to viewers, oldest first. An album is one job."""
    jobs: dict = {}
    for m in sorted(state["materials"].values(), key=lambda m: m["id"]):
        if m.get("own_voice") and not is_reference(m) and not m.get("done") and m.get("attempts", 0) < OWN_VOICE_ATTEMPTS:
            jobs.setdefault(m.get("album") or -m["id"], []).append(m)
    return list(jobs.values())


def next_format(state: dict, content: dict, ready_cities: set[str]) -> dict:
    """Pick what the next reel is about.

    Languages alternate. Rubric and length take the value used least so far in that
    language. The city is the one that has waited longest in that language, among those
    with material of their own; reels for all cities take their turn with them.
    """
    reels = state["reels"]
    language = content["languages"][len(reels) % len(content["languages"])]

    def least_used(key: str, options: list):
        same_language = [r[key] for r in reels if r["language"] == language]
        everywhere = [r[key] for r in reels]
        return min(options, key=lambda o: (same_language.count(o), everywhere.count(o)))

    def last_reel(city: str) -> tuple[int, int]:
        turns = [i for i, r in enumerate(reels) if r["city"] == city]
        return max((i for i in turns if reels[i]["language"] == language), default=-1), max(turns, default=-1)

    return {
        "language": language,
        "city": min([c for c in content["cities"] if c in ready_cities] + [ALL_CITIES], key=last_reel),
        "rubric": least_used("rubric", content["rubrics"]),
        "seconds": least_used("seconds", content["durations"]),
    }


def record_reel(state: dict, reel: dict, used_ids: list[int]) -> None:
    state["reels"].append(reel)
    number = len(state["reels"])
    for material_id in set(used_ids):
        material = state["materials"][str(material_id)]
        material["uses"] += 1
        material["last_reel"] = number
