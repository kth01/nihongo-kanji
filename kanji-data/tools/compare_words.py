"""예시 단어를 다시 고른 뒤, 이전 데이터와 비교해 바뀐 내역을 적는다.
usage: python -I compare_words.py <받은 폴더> <이전 joyo_words.json> <kanji-data 폴더>

출력: kanji-data/word_changes.csv — 한자·읽기 칸마다 빠진 단어, 새로 들어온 단어, 뜻이 바뀐 단어와 그 근거
빠진 이유는 JMdict 표시로 다시 판단해요 (merge_words.py 와 같은 기준).
"""
import collections, csv, gzip, json, os, re, sys
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
SRC, OLD, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
COMMON = {"news1", "ichi1", "spec1", "spec2", "gai1"}
BAD_K = {"rK", "sK", "iK", "oK", "io", "ateji"}
BAD_R = {"ok", "rk", "sk", "ik", "gikun"}
def pri_score(tags):
    return (100 if tags & COMMON else 0) + sum(50 - int(m.group(1)) for t in tags for m in [re.match(r"nf(\d\d)", t)] if m)
with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    head = f.read(1 << 20).decode("utf-8", "replace")
CODE = {d: c for c, d in re.findall(r'<!ENTITY (\S+) "(.*?)">', head)}
DESC = {c: d for d, c in CODE.items()}

A = json.load(open(OLD, encoding="utf-8"))
B = json.load(open(os.path.join(OUT, "joyo_words.json"), encoding="utf-8"))
over = {}
with open(os.path.join(OUT, "word_ko_overrides.csv"), encoding="utf-8-sig", newline="") as f:
    for o in csv.DictReader(f): over[(o["단어"], o["읽기"])] = o

def slotmap(D): return {(k, g["r"]): g for k, gs in D.items() for g in gs}
SA, SB = slotmap(A), slotmap(B)
wa = {(w["f"], w["y"]): w for g in SA.values() for w in g["w"]}
need = set(wa)
info = {}
with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "entry": continue
        kels = el.findall("k_ele")
        if not any((k.findtext("keb"), r.findtext("reb")) in need for k in kels for r in el.findall("r_ele")):
            el.clear(); continue
        any_kpri = any(pri_score({x.text for x in k.findall("ke_pri")}) > 0 for k in kels)
        g0 = "; ".join(x.text for x in el.find("sense").findall("gloss")[:3])
        for k in kels:
            for r in el.findall("r_ele"):
                key = (k.findtext("keb"), r.findtext("reb"))
                if key not in need: continue
                restr = [x.text for x in r.findall("re_restr")]
                if restr and key[0] not in restr: continue
                e = {"kinf": {CODE.get(x.text, x.text) for x in k.findall("ke_inf")},
                     "rinf": {CODE.get(x.text, x.text) for x in r.findall("re_inf")},
                     "kpri": {x.text for x in k.findall("ke_pri")}, "rpri": {x.text for x in r.findall("re_pri")},
                     "any_kpri": any_kpri, "g0": g0}
                if key not in info or g0 == wa[key].get("en"): info[key] = e
        el.clear()

def reason(key):
    o = over.get(key)
    if o and o["한국어"] == "-": return "제외 지정", o.get("메모", ""), "word_ko_overrides.csv"
    e = info.get(key)
    if not e: return "다른 단어로 바뀜", "", ""
    bad = (e["kinf"] & BAD_K) | (e["rinf"] & BAD_R)
    pri = f"표기 {'·'.join(sorted(e['kpri'])) or '없음'} / 읽기 {'·'.join(sorted(e['rpri'])) or '없음'}"
    if bad:
        return "옛 표기·드문 표기", "JMdict 표시: " + ", ".join(f"{c}({DESC.get(c, c)})" for c in sorted(bad)), "JMdict"
    if pri_score(e["rpri"]) == 0:
        return "흔하지 않은 읽기", f"이 읽기에 1등급 빈도 표시가 없음 ({pri})", "JMdict"
    if pri_score(e["kpri"]) == 0 and e["any_kpri"]:
        return "흔하지 않은 표기", f"같은 단어의 다른 표기에만 빈도 표시가 있음 ({pri})", "JMdict"
    return "다른 단어로 바뀜", "기준에 맞는 단어가 들어오면서 순위에서 밀림 (또는 예외 칸은 1개만 남김)", "JMdict"

rows, cnt = [], collections.Counter()
for slot in SA:
    ga, gb = SA[slot], SB.get(slot, {"w": []})
    a = {(w["f"], w["y"]): w for w in ga["w"]}; b = {(w["f"], w["y"]): w for w in gb["w"]}
    added = [w for key, w in b.items() if key not in a]
    new_txt = ", ".join(f'{w["f"]} {w["y"]}' for w in added) or ("(비움: " + gb.get("gap", "") + ")" if not gb["w"] else "(교체 없음)")
    for key, w in a.items():
        if key in b:
            if w.get("ko") != b[key].get("ko"):
                o = over.get(key, {})
                rows.append([slot[0], slot[1], key[0], key[1], "(같은 단어)", w.get("ko", ""), b[key].get("ko", ""), "뜻 수정",
                             o.get("메모", ""), "JMdict 영어 뜻·품사 + AI 판단", "ai_translated"]); cnt["뜻 수정"] += 1
            continue
        typ, why, src = reason(key)
        rows.append([slot[0], slot[1], key[0], key[1], new_txt, w.get("ko", ""), "", typ, why, src, "수정함"]); cnt[typ] += 1
    for w in added:
        key = (w["f"], w["y"])
        st = "예외 허용" if w.get("x") else {"번역": "ai_translated", "한자어": "auto_matched", "직접": "manual"}.get(w.get("kt"), "")
        why = w.get("x") or (over.get(key, {}).get("메모", "") if w.get("kt") == "번역" else "한국 한자어 자동 (AI 검토)")
        rows.append([slot[0], slot[1], "(새 단어)", "", f'{w["f"]} {w["y"]}', "", w.get("ko", ""), "새 단어",
                     why, "JMdict + JmdictFurigana" if w.get("kt") != "직접" else "word_extra.csv", st]); cnt["새 단어"] += 1

with open(os.path.join(OUT, "word_changes.csv"), "w", encoding="utf-8-sig", newline="") as fo:
    wr = csv.writer(fo, lineterminator="\n")
    wr.writerow(["한자", "읽기 칸", "원본 단어", "원본 읽기", "수정 (새 단어)", "원본 한국어 뜻", "수정 한국어 뜻",
                 "오류 유형", "수정 근거", "출처", "검증 상태"])
    wr.writerows(rows)

ua = set(wa); ub = {(w["f"], w["y"]) for g in SB.values() for w in g["w"]}
lost = [s for s in SA if SA[s]["w"] and not SB[s]["w"]]
gained = [s for s in SA if not SA[s]["w"] and SB[s]["w"]]
print(json.dumps({"rows": len(rows), **cnt,
                  "slots_before": sum(len(g["w"]) for g in SA.values()), "slots_after": sum(len(g["w"]) for g in SB.values()),
                  "unique_before": len(ua), "unique_after": len(ub), "unique_removed": len(ua - ub), "unique_added": len(ub - ua),
                  "readings_with_words_before": sum(1 for g in SA.values() if g["w"]),
                  "readings_with_words_after": sum(1 for g in SB.values() if g["w"]),
                  "readings_emptied": len(lost), "readings_filled": len(gained),
                  "kanji_without_words": [k for k, gs in B.items() if not any(g["w"] for g in gs)]}, ensure_ascii=False))
