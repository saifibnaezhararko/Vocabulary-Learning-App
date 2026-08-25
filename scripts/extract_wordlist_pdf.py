"""Extract vocabulary from VocabPractice FREE Wordlist.pdf into JSON."""
import json
import re

import pdfplumber

PDF_PATH = "VocabPractice FREE Wordlist.pdf"


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def main():
    all_rows = []
    with pdfplumber.open(PDF_PATH) as pdf:
        for i, page in enumerate(pdf.pages):
            tables = page.extract_tables() or []
            for table in tables:
                if not table:
                    continue
                start = 0
                if table[0] and table[0][0] and str(table[0][0]).strip().lower() == "word":
                    start = 1
                for row in table[start:]:
                    if not row or not any(row):
                        continue
                    cells = [clean(c) if c else "" for c in row]
                    while len(cells) < 5:
                        cells.append("")
                    word, meaning, bengali, synonyms, sentence = cells[:5]
                    if not word or word.lower() == "word":
                        continue
                    syn_list = [s.strip() for s in re.split(r"[,;/]", synonyms) if s.strip()]
                    all_rows.append(
                        {
                            "english": word,
                            "english_meaning": meaning,
                            "bengali_meaning": bengali or meaning,
                            "synonyms": syn_list,
                            "example_sentences": [sentence] if sentence else [],
                            "page": i + 1,
                        }
                    )

    seen = set()
    unique = []
    for row in all_rows:
        key = row["english"].lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)

    with open("parsed_words_unique.json", "w", encoding="utf-8") as f:
        json.dump(unique, f, ensure_ascii=False, indent=2)

    with open("parse_summary.txt", "w", encoding="utf-8") as f:
        f.write(f"total_rows={len(all_rows)}\n")
        f.write(f"unique={len(unique)}\n")
        f.write("first10=" + ", ".join(u["english"] for u in unique[:10]) + "\n")
        f.write("last10=" + ", ".join(u["english"] for u in unique[-10:]) + "\n")
        # pages coverage
        pages = sorted({u["page"] for u in unique})
        f.write(f"pages_with_words={pages}\n")
        empty_bn = sum(1 for u in unique if not u["bengali_meaning"])
        f.write(f"missing_bengali={empty_bn}\n")

    print(f"OK unique={len(unique)} total={len(all_rows)}")


if __name__ == "__main__":
    main()
