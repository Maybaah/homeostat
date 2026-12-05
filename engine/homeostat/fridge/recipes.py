from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .vocab import BY_NAME, FOODS, PANTRY, SUBSTITUTES

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "fridge"
RECIPES_PATH = ARTIFACTS / "recipes.json"
RECIPE_SOURCE = {
    "name": "Public Domain Recipes",
    "url": "https://github.com/ronaldl29/public-domain-recipes",
    "licence": "Unlicense (public domain)",
}


@lru_cache(maxsize=1)
def _terms() -> list[tuple[re.Pattern, str, str | None]]:
    pairs: list[tuple[str, str | None]] = [(t, f.name) for f in FOODS for t in f.terms]
    pairs += [(t, None) for t in PANTRY]
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    return [(re.compile(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])"), t, name) for t, name in pairs]


def normalize(text: str) -> tuple[set[str], set[str]]:
    """Map free text (an ingredient line or an item name) to (vocabulary names, pantry terms)."""
    s = re.sub(r"\([^)]*\)", " ", text.lower().replace("’", "'"))
    s = re.sub(r"[^a-z' -]", " ", s)
    s = re.sub(r"\bjuice (?:and zest )?of\b", " ", s)
    found: set[str] = set()
    pantry: set[str] = set()
    for pat, term, name in _terms():
        if pat.search(s):
            (found if name else pantry).add(name or term)
            s = pat.sub(" ", s)
    return found, pantry


def canonical_item(name: str) -> str | None:
    if name.lower() in BY_NAME:
        return name.lower()
    found, _ = normalize(name)
    return sorted(found, key=len, reverse=True)[0] if found else None


def satisfied(need: str, have: set[str]) -> bool:
    if need in have:
        return True
    if any(BY_NAME[h].parent == need for h in have if h in BY_NAME):
        return True
    return bool(SUBSTITUTES.get(need, set()) & have)


@dataclass
class Match:
    recipe: dict
    uses: list[str]
    missing: list[str]
    coverage: float


@lru_cache(maxsize=1)
def load_recipes() -> list[dict]:
    if not RECIPES_PATH.exists():
        return []
    return json.loads(RECIPES_PATH.read_text(encoding="utf-8"))["recipes"]


def suggest(have: set[str], limit: int = 5, min_uses: int = 1) -> list[Match]:
    out = []
    for r in load_recipes():
        keys = r["keys"]
        if not keys:
            continue
        uses = [k for k in keys if satisfied(k, have)]
        if len(uses) < min_uses:
            continue
        missing = [k for k in keys if k not in uses]
        out.append(Match(r, uses, missing, len(uses) / len(keys)))
    out.sort(key=lambda m: (-m.coverage, len(m.missing), -len(m.uses), m.recipe.get("minutes") or 999))
    return out[:limit]


def _minutes(text: str) -> int:
    total = 0
    for n, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|minutes)\b", text.lower()):
        total += float(n) * (60 if unit.startswith("h") else 1)
    return int(total)


def parse_markdown(text: str, slug: str) -> dict | None:
    m = re.match(r"---\s*\n(.*?)\n---\s*\n(.*)", text, re.S)
    if not m:
        return None
    front, body = m.groups()
    title = re.search(r"^title:\s*['\"]?(.*?)['\"]?\s*$", front, re.M)
    tags = re.search(r"^tags:\s*\[(.*?)\]", front, re.M)
    sections: dict[str, list[str]] = {}
    current = "_"
    for line in body.splitlines():
        h = re.match(r"^#+\s*(.+)$", line)
        if h:
            current = h.group(1).strip().lower()
            continue
        sections.setdefault(current, []).append(line)
    ingredients = [
        re.sub(r"^[-*]\s*", "", ln).strip() for ln in sections.get("ingredients", []) if re.match(r"^\s*[-*]\s+\S", ln)
    ]
    steps = []
    for ln in sections.get("directions", []) + sections.get("instructions", []):
        s = re.sub(r"^\s*(\d+[.)]|[-*])\s*", "", ln).strip()
        if s:
            steps.append(s)
    if not ingredients or not steps:
        return None
    meta = "\n".join(sections.get("_", []))
    prep = re.search(r"Prep time:\s*([^\n]*)", meta)
    cook = re.search(r"Cook time:\s*([^\n]*)", meta)
    minutes = sum(_minutes(x.group(1)) for x in (prep, cook) if x) or None
    keys: set[str] = set()
    pantry: set[str] = set()
    for ing in ingredients:
        f, p = normalize(ing)
        keys |= f
        pantry |= p
    return {
        "id": slug,
        "title": title.group(1).strip() if title else slug.replace("-", " ").title(),
        "tags": [t.strip(" '\"") for t in tags.group(1).split(",")] if tags else [],
        "minutes": minutes,
        "ingredients": ingredients,
        "keys": sorted(keys),
        "steps": steps,
        "url": f"https://publicdomainrecipes.com/{slug}/",
    }


def build(source_dir: Path, commit: str | None = None) -> dict:
    recipes = []
    for md in sorted((source_dir / "content").glob("*.md")):
        if md.name.startswith("_"):
            continue
        r = parse_markdown(md.read_text(encoding="utf-8", errors="replace"), md.stem)
        if r:
            recipes.append(r)
    data = {"source": {**RECIPE_SOURCE, "commit": commit}, "count": len(recipes), "recipes": recipes}
    RECIPES_PATH.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return data


if __name__ == "__main__":
    import sys

    d = build(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
    with_keys = sum(1 for r in d["recipes"] if r["keys"])
    print(f"wrote {RECIPES_PATH}: {d['count']} recipes, {with_keys} with fridge ingredients")
