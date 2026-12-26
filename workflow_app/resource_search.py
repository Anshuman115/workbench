"""Small typo-tolerant title/description search without an external index."""
import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache


def normalise(value):
    value = unicodedata.normalize('NFKD', value.casefold())
    return ' '.join(re.findall(r'[^\W_]+', ''.join(c for c in value if not unicodedata.combining(c))))


@lru_cache(maxsize=128)
def query_words(value):
    return normalise(value[:200]).split()[:10]


def word_score(query, words):
    best = 0.0
    for word in words:
        if query == word:
            return 1.0
        if word.startswith(query):
            best = max(best, 0.93)
        if len(query) >= 4 and abs(len(query) - len(word)) <= 2:
            ratio = SequenceMatcher(None, query, word, autojunk=False).ratio()
            if ratio >= (0.78 if len(query) < 8 else 0.82):
                best = max(best, ratio * 0.9)
    return best


def resource_score(query, title, description):
    tokens = query_words(query)
    if not tokens:
        return 0
    title_words = set(normalise(title or '').split())
    description_words = set(normalise(description or '').split())
    scores = []
    for token in tokens:
        score = max(word_score(token, title_words) * 1.25, word_score(token, description_words))
        if not score:
            return 0
        scores.append(score)
    return sum(scores) / len(scores)
