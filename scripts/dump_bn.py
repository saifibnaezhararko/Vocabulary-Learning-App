import json
from pathlib import Path

words = json.loads(Path("parsed_words_unique.json").read_text(encoding="utf-8"))
Path("bn_dump.txt").write_text(
    "\n".join(f"{w['english']}\t{w['bengali_meaning']}" for w in words),
    encoding="utf-8",
)
print(len(words))
