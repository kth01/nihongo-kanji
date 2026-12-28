"""위키낱말사전(영어판) 한국어 항목에서 한자 1글자의 훈음을 뽑는다.
usage: python -I extract_wiktionary_hunum.py <kaikki Korean jsonl> <out json>

입력: https://kaikki.org/dictionary/Korean/kaikki.org-dictionary-Korean.jsonl
      (Wiktionary 추출본, CC BY-SA 4.0)
출력: {"答": [["답할", "답"]], "樂": [["노래", "악"], ["즐길", "락"], ...], ...}
      글자마다 (훈, 음) 을 위키낱말사전에 실린 순서대로. 두음법칙 형태(즐길 낙)는 뺀다.
"""
import json, re, sys

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT = sys.argv[1], sys.argv[2]

HAN = r"\u3400-\u9fff\uf900-\ufaff"
PAREN_HAN = re.compile(rf"\([{HAN}]+\)")          # 차례(次例) → 차례
ITEM = re.compile(r"([^(),]+?) ([가-힣]) \([^)]*\)")

res = {}
with open(SRC, encoding="utf-8") as f:
    for line in f:
        if not line.startswith('{"'):
            continue
        j = json.loads(line)
        w = j.get("word", "")
        if len(w) != 1 or not re.match(rf"[{HAN}\U00020000-\U0002FFFF]", w):
            continue
        for t in j.get("head_templates", []):
            if t.get("name") != "ko-hanja":
                continue
            exp = t.get("expansion", "")
            i = exp.find("(eumhun ")
            if i < 0:
                continue
            body = PAREN_HAN.sub("", exp[i + len("(eumhun "):-1])
            for part in body.split(", "):
                if part.startswith("word-initial"):
                    continue
                m = ITEM.fullmatch(part.strip())
                if not m:
                    continue
                hun, eum = m.group(1).strip(), m.group(2)
                lst = res.setdefault(w, [])
                if [hun, eum] not in lst:
                    lst.append([hun, eum])

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, indent=0)
print("chars", len(res))
