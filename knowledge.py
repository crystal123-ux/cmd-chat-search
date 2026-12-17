import json
from pathlib import Path


def normalize(text):
    return "".join(character for character in text.casefold() if character.isalnum())


def bigrams(text):
    return set(zip(text, text[1:]))


def lookup(question):
    query = normalize(question)
    if not query:
        return None
    path = Path(__file__).with_name("knowledge.json")
    entries = json.loads(path.read_text(encoding="utf-8"))
    query_pairs = bigrams(query)
    best_entry, best_score = None, 0.0
    for entry in entries:
        if not all(normalize(anchor) in query for anchor in entry["anchors"]):
            continue
        for phrase in (entry["title"], *entry["aliases"]):
            keyword = normalize(phrase)
            pairs = bigrams(keyword)
            score = 2 * len(query_pairs & pairs) / max(1, len(query_pairs) + len(pairs))
            if score >= 0.38 and score > best_score:
                best_entry, best_score = entry, score
    return best_entry
