import re
import sys
import time
from pathlib import Path
from typing import NamedTuple

import requests

SCRYFALL_COLLECTION_URL = "https://api.scryfall.com/cards/collection"
BATCH_SIZE = 75
REQUEST_DELAY_SECONDS = 0.1

HEADERS = {
    "User-Agent": "mtg-price-tracker/0.1 (personal project)",
    "Accept": "application/json",
}

LINE_RE = re.compile(r"^(\d+)\s+(.+)$")


class DeckEntry(NamedTuple):
    quantity: int
    name: str
    section: str  # "main" or "sideboard"


def parse_decklist(path: Path) -> list[DeckEntry]:
    entries = []
    section = "main"
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.lower() == "sideboard":
            section = "sideboard"
            continue
        match = LINE_RE.match(line)
        if not match:
            continue
        quantity, name = match.groups()
        entries.append(DeckEntry(int(quantity), name.strip(), section))
    return entries


def fetch_prices(names: list[str]) -> dict[str, dict]:
    unique_names = sorted(set(names))
    results: dict[str, dict] = {}
    for i in range(0, len(unique_names), BATCH_SIZE):
        batch = unique_names[i : i + BATCH_SIZE]
        identifiers = [{"name": name} for name in batch]
        response = requests.post(
            SCRYFALL_COLLECTION_URL,
            headers=HEADERS,
            json={"identifiers": identifiers},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        for card in payload["data"]:
            results[card["name"]] = card
            for face in card.get("card_faces", []):
                results.setdefault(face["name"], card)
        for missing in payload.get("not_found", []):
            print(f"warning: card not found on Scryfall: {missing.get('name')}", file=sys.stderr)
        if i + BATCH_SIZE < len(unique_names):
            time.sleep(REQUEST_DELAY_SECONDS)
    return results


def price_for(card: dict) -> float | None:
    prices = card.get("prices", {})
    usd = prices.get("usd") or prices.get("usd_foil")
    return float(usd) if usd is not None else None


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: python price_tracker.py <decklist.txt>", file=sys.stderr)
        sys.exit(1)

    deck_path = Path(sys.argv[1])
    entries = parse_decklist(deck_path)
    prices = fetch_prices([entry.name for entry in entries])

    section_totals = {"main": 0.0, "sideboard": 0.0}
    print(f"{'Qty':<4} {'Card':<35} {'Unit':>8} {'Total':>8}")
    print("-" * 58)
    current_section = None
    for entry in entries:
        if entry.section != current_section:
            current_section = entry.section
            print(f"\n[{current_section.upper()}]")
        card = prices.get(entry.name)
        unit_price = price_for(card) if card else None
        if unit_price is None:
            print(f"{entry.quantity:<4} {entry.name:<35} {'--':>8} {'--':>8}")
            continue
        line_total = unit_price * entry.quantity
        section_totals[entry.section] += line_total
        print(f"{entry.quantity:<4} {entry.name:<35} {unit_price:>8.2f} {line_total:>8.2f}")

    print("\n" + "-" * 58)
    print(f"Main deck total:  ${section_totals['main']:.2f}")
    print(f"Sideboard total:  ${section_totals['sideboard']:.2f}")
    print(f"Grand total:      ${section_totals['main'] + section_totals['sideboard']:.2f}")


if __name__ == "__main__":
    main()
