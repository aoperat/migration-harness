import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def load_schema(name: str) -> dict:
    return json.loads((Path(__file__).parent / f"{name}.json").read_text(encoding="utf-8-sig"))
