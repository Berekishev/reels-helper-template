"""From script, timings and cards to the graphics of one reel."""

import anthropic

from . import agents, motion, render
from .state import ALL_CITIES

HOOK_SECONDS = 2.8
MIN_CARD = 2.0
PHRASE_SECONDS = 3.2



def _figures(text: str) -> set[str]:
    """Numbers in a text, with thousands written as 10 000 or 10000 treated alike."""
    figures, current = set(), ""
    chars = text + "|"
    for i, char in enumerate(chars):
        if char.isdigit():
            current += char
        elif not (char in " \u00a0" and current and chars[i + 1:i + 4].isdigit() and len(chars[i + 1:i + 4]) == 3):
            if current:
                figures.add(current)
            current = ""
    return figures


def cards_on_timeline(cards, line_times, cta_from: float, hook_to: float, known_text: str) -> list[dict]:
    """Keep only cards that fit, do not overlap, and show no figure the company never gave."""
    result, free_from = [], hook_to
    known = _figures(known_text)
    for card in sorted(cards, key=lambda c: c.first_line):
        first, last = card.first_line, card.last_line
        if not (0 <= first <= last < len(line_times)):
            continue
        shown = " ".join([card.title, card.value, card.note, *card.items])
        enough = bool(card.value.strip()) if card.kind == "number" else 2 <= len(card.items) <= 4
        if not enough or not _figures(shown) <= known:
            print(f"Dropping card: {shown}")
            continue
        start = max(free_from, line_times[first][0])
        end = min(cta_from, max(line_times[last][1] + 0.3, start + MIN_CARD))
        if end - start < MIN_CARD:
            continue
        result.append({"kind": card.kind, "from": round(start, 3), "to": round(end, 3), "title": card.title,
                       "value": card.value, "note": card.note, "items": card.items})
        free_from = end
    return result[:1]


def phrases_on_timeline(phrases, words: list[dict], line_times, cards: list[dict], hook_to: float,
                        cta_from: float, spoken: str) -> list[dict]:
    """Key phrases at the moment they are said. Only words that were really spoken get on screen."""
    plain = lambda s: " ".join("".join(c if c.isalnum() else " " for c in s.lower()).split())
    said, result = f" {plain(spoken)} ", []
    for phrase in sorted(phrases, key=lambda p: p.line):
        text = phrase.text.strip(" .,!?…")
        if not 0 <= phrase.line < len(line_times) or not plain(text) or f" {plain(text)} " not in said:
            print(f"Dropping phrase: {text}")
            continue
        begins, ends = line_times[phrase.line]
        first = plain(text).split()[0]
        at = next((w["start"] for w in words if begins - 0.05 <= w["start"] <= ends and first in plain(w["text"]).split()),
                  begins)
        if result and at - 0.4 - result[-1]["from"] >= 1.4:  # the one before makes room
            result[-1]["to"] = round(min(result[-1]["to"], at - 0.4), 3)
        start = max(at - 0.1, hook_to + 0.2, result[-1]["to"] + 0.2 if result else 0)
        end = min(start + PHRASE_SECONDS, cta_from - 0.2)
        if start > at + 1.5 or end - start < 1.5 or any(start < c["to"] and c["from"] < end for c in cards):
            continue
        result.append({"from": round(start, 3), "to": round(end, 3), "text": text[:1].upper() + text[1:],
                       "act": phrase.act, "shows": phrase.shows})
    return result[:4]


def subtitle_groups(words: list[dict], total: float) -> list[dict]:
    groups = render.group_words(words)
    result = []
    for i, group in enumerate(groups):
        end = groups[i + 1][0]["start"] if i + 1 < len(groups) else total
        result.append({"start": group[0]["start"], "end": min(end, group[-1]["end"] + 0.6), "words": group})
    return result


def city_name(brand: dict, language: str, city: str) -> str:
    return brand["cities_ru"].get(city, city) if language == "ru" else city


def contact_lines(brand: dict, language: str, city: str) -> str:
    """The number of one city, or every number with its cities."""
    contacts = brand["contacts"]
    if city != ALL_CITIES:
        return contacts.get(city, "")
    cities: dict[str, list[str]] = {}
    for name, number in contacts.items():
        if number:
            cities.setdefault(number, []).append(city_name(brand, language, name))
    return "\n".join(f"{', '.join(names)}: {number}" for number, names in cities.items())


def cta_text(config: dict, language: str, city: str) -> dict:
    brand = config["brand"]
    contacts = contact_lines(brand, language, city)
    return {"title": brand["everywhere"][language] if city == ALL_CITIES else city_name(brand, language, city),
            "button": brand["button"][language],
            "badges": brand["badges"][language], "contacts": contacts}


def build_reel(config: dict, language: str, city: str, hook: str, words: list[dict], cards: list,
               line_times: list, cuts: list[float], cta_from: float, total: float, spoken: str,
               phrases: list = (), subtitled: bool = False) -> dict:
    """The data a design draws from."""
    hook_to = min(HOOK_SECONDS, cta_from)
    near_hook = [c for c in cuts if 1.6 <= c <= 4.0]
    if near_hook:  # the title leaves together with the first shot
        hook_to = min(near_hook, key=lambda c: abs(c - HOOK_SECONDS))
    brand = config["brand"]
    known = " ".join([*brand["facts"], brand["about"], spoken])
    # Without a real cut a wipe would only hide the speaker, so it needs one.
    wipes = [round(hook_to, 3)] if near_hook else []
    shown = cards_on_timeline(cards, line_times, cta_from, hook_to, known)
    return {"total": round(total, 3), "language": language, "accent": config["design"]["accent"], "brand": brand["name"],
            "hook": {"title": hook, "to": round(hook_to, 3)}, "groups": subtitle_groups(words, total) if subtitled else [],
            "wipes": wipes, "cards": shown,
            "phrases": phrases_on_timeline(phrases, words, line_times, shown, hook_to, cta_from, spoken),
            "cta": {"from": round(cta_from, 3), **cta_text(config, language, city)}}


def preview_moments(reel: dict) -> list[float]:
    end, cta = reel["total"], reel["cta"]["from"]
    moments = [0.25, min(1.4, reel["hook"]["to"] - 0.4)]
    for card in reel["cards"]:
        moments += [card["from"] + 0.7, card["to"] - 0.5]
    moments += [phrase["from"] + after for phrase in reel["phrases"] for after in (0.8, 1.9)]
    moments += [(reel["hook"]["to"] + cta) / 2, cta + 0.4, end - 0.3]
    return sorted({round(min(max(m, 0), end - 0.05), 2) for m in moments})[:16]


async def _draw_with(reel, code, footage, folder):
    moments = preview_moments(reel)
    paths, problems = await motion.preview(reel, code, moments, folder / "preview")
    return moments, render.contact_sheet(footage, paths, moments, folder), problems


async def create(claude, config: dict, reel: dict, footage, folder, past_ideas: list[str],
                 style: dict | None = None) -> tuple[str, str]:
    """Claude's own design for this reel: written, looked at, corrected. Returns (idea, code)."""
    try:
        first = agents.design_motion(claude, config, reel, past_ideas, style)
        idea, code, working = first.idea, first.code, None
        for _ in range(config["design"]["revisions"]):
            sheet, moments, problems = None, [], []
            try:
                moments, sheet, problems = await _draw_with(reel, code, footage, folder)
                working = code
            except motion.DesignError as error:
                problems = [f"The code fails: {error}"]
            review = agents.review_design(claude, config, reel, code, sheet, moments, problems, style)
            if review.good and working == code:
                return idea, code
            if not review.code.strip():
                break
            code = review.code
        if code != working:  # the last correction has not been run yet
            try:
                await _draw_with(reel, code, footage, folder)
                working = code
            except motion.DesignError as error:
                print(f"Last correction does not run: {error}")
        if working:
            return idea, working
    except (RuntimeError, anthropic.APIError) as error:
        print(f"Design agent failed: {error}")
    print("Using the plain design")
    return "", motion.DEFAULT_DESIGN


async def draw(reel: dict, code: str, folder) -> tuple:
    """Frame folder and effects track. Falls back to the plain design if this one breaks midway."""
    for attempt, design in enumerate((code, motion.DEFAULT_DESIGN)):
        layer = folder / f"layer_{attempt}"
        try:
            cues = await motion.draw_layer(reel, design, layer)
            return layer, motion.write_effects(cues, reel["total"], folder / "effects.wav")
        except Exception as error:  # a reel with plain subtitles beats no reel
            print(f"Could not draw the design: {error}")
    return None, None


def plain_subtitles(reel: dict, words: list[dict]) -> str:
    cta = reel["cta"]
    card = "\n".join(filter(None, [cta["title"], cta["button"], cta["contacts"]]))
    return render.subtitles(words if reel["groups"] else [], reel["hook"]["title"], reel["brand"], card, cta["from"], reel["total"])
