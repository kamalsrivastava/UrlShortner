from pymongo import ReturnDocument

from .config import settings

_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_BASE = len(_ALPHABET)

# Multiplicative permutation to make sequential counter values look random.
# Must be coprime with 62**N for the encoding range. 1_337_421_113 is odd and
# not divisible by 31 (the only odd prime factor of 62), so it's coprime with
# every power of 62 — i.e. the mapping is bijective.
_SCRAMBLE = 1_337_421_113
_SCRAMBLE_MOD = _BASE ** 7  # 7-char ceiling, plenty of headroom


def encode_base62(num: int) -> str:
    if num == 0:
        return _ALPHABET[0]
    out = []
    while num > 0:
        out.append(_ALPHABET[num % _BASE])
        num //= _BASE
    return "".join(reversed(out))


def _scramble(n: int) -> int:
    return (n * _SCRAMBLE) % _SCRAMBLE_MOD


async def next_short_code(db) -> str:
    """Atomically allocate the next short code via a Mongo counter doc.

    findOneAndUpdate with $inc is atomic under concurrent writes, so this is
    collision-free even with many app replicas.
    """
    doc = await db.counters.find_one_and_update(
        {"_id": "short_code"},
        {"$inc": {"value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    raw = settings.counter_start + doc["value"]
    return encode_base62(_scramble(raw)).rjust(settings.short_code_min_len, "0")
