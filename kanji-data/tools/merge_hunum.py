"""상용한자(KANJIDIC2 grade 1-6, 8)에 libhangul 한국 훈음을 붙인다.
usage: python -I merge_hunum.py <src_dir> <out_dir>
"""
import collections, csv, gzip, json, os, re, sys
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)

# ---------- KANJIDIC2 ----------
kd = {}
with gzip.open(os.path.join(SRC, "kanjidic2.xml.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "character":
            continue
        lit = el.findtext("literal")
        misc = el.find("misc")
        grade = misc.findtext("grade")
        rm = el.find("reading_meaning")
        on, kun, ko, en = [], [], [], []
        if rm is not None:
            for r in rm.iter("reading"):
                t = r.get("r_type")
                if t == "ja_on": on.append(r.text)
                elif t == "ja_kun": kun.append(r.text)
                elif t == "korean_h": ko.append(r.text)
            for m in rm.iter("meaning"):
                if m.get("m_lang") is None: en.append(m.text)
        kd[lit] = dict(
            grade=int(grade) if grade else None,
            strokes=int(misc.findtext("stroke_count")),
            strokes_all=[int(s.text) for s in misc.findall("stroke_count")],
            freq=int(misc.findtext("freq")) if misc.findtext("freq") else None,
            jlpt_old=int(misc.findtext("jlpt")) if misc.findtext("jlpt") else None,
            on=on, kun=kun, ko=ko, en=en)
        el.clear()

joyo = [c for c, d in kd.items() if d["grade"] in (1, 2, 3, 4, 5, 6, 8)]
joyo.sort(key=lambda c: (kd[c]["grade"] if kd[c]["grade"] != 8 else 7, kd[c]["freq"] or 9999, c))
print("joyo count", len(joyo))

# ---------- Unihan ----------
VARIANT_KEYS = ["kJapaneseOldVariant", "kTraditionalVariant", "kSemanticVariant",
                "kZVariant", "kSpecializedSemanticVariant", "kCompatibilityVariant"]
uvar = collections.defaultdict(dict)
def ucp(s): return chr(int(s[2:], 16))
with open(os.path.join(SRC, "unihan", "Unihan_Variants.txt"), encoding="utf-8") as f:
    for line in f:
        if line.startswith("#") or not line.strip(): continue
        cp, key, val = line.rstrip("\n").split("\t")
        if key in VARIANT_KEYS:
            uvar[ucp(cp)][key] = [ucp(v.split("<")[0]) for v in val.split()]
uhangul = {}
with open(os.path.join(SRC, "unihan", "Unihan_Readings.txt"), encoding="utf-8") as f:
    for line in f:
        if "\tkHangul\t" in line:
            cp, _, val = line.rstrip("\n").split("\t")
            uhangul[ucp(cp)] = [v.split(":")[0] for v in val.split()]

# ---------- libhangul hanja.txt ----------
REF = re.compile(r"^(.)(?:와|과|의) (同字|略字|俗字|本字|古字|譌字|簡體字|古文)")
PROPER = re.compile(r"^(성|사람의 성|사람 이름|땅 이름|나라 이름|물 이름|산 이름|고을 이름|벼슬 이름|지명|인명)$")
lh = collections.defaultdict(list)   # char -> [(eum, [hun,...], [refchar,...])]
with open(os.path.join(SRC, "hanja.txt"), encoding="utf-8") as f:
    for line in f:
        if line.startswith("#") or ":" not in line: continue
        p = line.rstrip("\n").split(":")
        if len(p) < 3 or len(p[1]) != 1 or not p[2]: continue
        eum, ch, comment = p[0], p[1], p[2]
        huns, refs = [], []
        for g in comment.split(", "):
            g = g.strip()
            m = REF.match(g)
            if m:
                refs.append(m.group(1)); continue
            if g.endswith(" " + eum):
                g = g[: -len(eum) - 1].strip()
            if g: huns.append(g)
        lh[ch].append((eum, huns, refs))

# ---------- 위키낱말사전(영어판) 한국어 한자 훈음 ----------
# extract_wiktionary_hunum.py 가 kaikki.org 추출본에서 만든 파일. 없으면 libhangul 만 쓴다.
wk = {}
wk_path = os.path.join(SRC, "wiktionary_hunum.json")
if os.path.exists(wk_path):
    wk = {ch: [tuple(x) for x in v] for ch, v in json.load(open(wk_path, encoding="utf-8")).items()}
print("wiktionary hunum chars", len(wk))

# 단어 속 읽기 빈도 (대표 음 고르기용)
word_cnt = collections.Counter()
with open(os.path.join(SRC, "hanja.txt"), encoding="utf-8") as f:
    for line in f:
        if line.startswith("#") or ":" not in line: continue
        p = line.split(":")
        if len(p) >= 2 and len(p[1]) > 1 and len(p[0]) == len(p[1]):
            for h, e in zip(p[1], p[0]): word_cnt[(h, e)] += 1

# Unihan 이 잇지 않는 신자체 → 정자 (libhangul 에 정자 훈음이 있는 것만 확인 후 추가)
MANUAL = {"青": "靑", "清": "淸", "舎": "舍", "既": "旣", "闘": "鬪", "舗": "舖",
          "閲": "閱", "姫": "姬", "尚": "尙", "毀": "毁",
          "唇": "脣"}   # 唇: 한국에서는 따로 놀랄 진, 일본어에서는 脣(입술 순)의 뜻으로 쓴다

def own_huns(ch): return any(h for _, h, _ in lh.get(ch, []))
def follow(ch):
    """ch 자신 또는 ch 의 libhangul 참조(略字/俗字 등)가 훈음을 가지면 그 글자"""
    if own_huns(ch): return ch
    for _, _, refs in lh.get(ch, []):
        for r in refs:
            if own_huns(r): return r
    return None
def has_huns(ch): return own_huns(ch)

def dueum(e):
    """두음법칙으로 바뀐 형태들 (락→낙, 력→역, 녀→여)"""
    o = ord(e) - 0xAC00
    if not 0 <= o < 11172: return set()
    ini, med, fin = o // 588, (o % 588) // 28, o % 28
    out = set()
    mk = lambda i: chr(0xAC00 + i * 588 + med * 28 + fin)
    y_like = med in (2, 6, 7, 12, 17, 20)      # ㅑ ㅕ ㅖ ㅛ ㅠ ㅣ
    if ini == 5: out.add(mk(11 if y_like else 2))   # ㄹ → ㅇ / ㄴ
    if ini == 2 and y_like: out.add(mk(11))          # ㄴ → ㅇ
    return out

VERB_FORM = re.compile(r"(?<!바)다$")   # 깎다·참다·볼록하다 (바다는 명사라 남긴다)

def is_compat(ch):
    """호환용 한자(社 U+FA4C 등): 모양만 같은 중복 코드라 구자체로 치지 않는다"""
    o = ord(ch)
    return 0xF900 <= o <= 0xFAFF or 0x2F800 <= o <= 0x2FA1F

def resolve(c):
    """(훈음을 가진 글자, 출처 설명) 또는 (None, None)

    구자체를 먼저 본다. 芸(향풀 운)·証(간할 정)·予(나 여)처럼 신자체가 한국에서
    다른 글자로 따로 쓰이면, 글자 그대로 찾으면 일본어와 상관없는 훈음이 나온다.
    일본어에서 이 글자는 구자체(藝·證·豫)의 뜻으로 쓰이므로 구자체 훈음을 쓴다."""
    for v in uvar[c].get("kJapaneseOldVariant", []):
        if v != c and not is_compat(v) and has_huns(v): return v, f"구자체 {v}"
    if c in MANUAL:
        t = follow(MANUAL[c])
        if t: return t, f"구자체 {MANUAL[c]} (수동)" + (f" → {t}" if t != MANUAL[c] else "")
    if has_huns(c): return c, "직접"
    for _, _, refs in lh.get(c, []):
        for r in refs:
            if has_huns(r): return r, f"libhangul 참조 {r}"
    for key in VARIANT_KEYS[1:]:
        for v in uvar[c].get(key, []):
            if v != c and has_huns(v): return v, f"이체자 {v} ({key[1:]})"
    return None, None

def eum_candidates(c, base):
    seen = []
    if base and base != c:
        # 구자체·이체자를 거쳐 찾았으면 그 글자의 음을 앞에 둔다 (芸 → 예 먼저, 운은 뒤)
        srcs = (kd.get(base, {}).get("ko", []), uhangul.get(base, []),
                kd.get(c, {}).get("ko", []), uhangul.get(c, []))
    else:
        srcs = (kd.get(c, {}).get("ko", []), [e for e, _, _ in lh.get(c, [])] if not base else [],
                uhangul.get(c, []))
    for src in srcs:
        for e in src:
            if e not in seen: seen.append(e)
    return seen

rows, missing = [], []
for c in joyo:
    d = kd[c]
    base, source = resolve(c)
    entry = dict(kanji=c, grade=d["grade"], strokes=d["strokes"], strokes_all=d["strokes_all"], freq=d["freq"],
                 jlpt_old=d["jlpt_old"], on=d["on"], kun=d["kun"], en=d["en"],
                 ko_eum=eum_candidates(c, base), base=base if base and base != c else None,
                 source=source or "없음", hunum=None, all_hunum=[], review=False)
    if base:
        readings = [(e, h) for e, h, _ in lh[base] if h]
        entry["all_hunum"] = [f"{h} {e}" for e, hs in readings for h in hs]
        # 대표 음: KANJIDIC/Unihan 한국음 순서 → libhangul 첫 음
        rd = [e for e, _ in readings]
        # 두음 형태(낙)는 본음(락)에 합쳐서 단어 빈도 계산
        canon = {e: e for e in rd}
        for a in rd:
            for b in rd:
                if b in dueum(a): canon[b] = a
        score = collections.Counter()
        for e in rd:
            score[canon[e]] += word_cnt[(base, e)] + word_cnt[(c, e)]
        order = entry["ko_eum"] + rd
        cands = sorted(set(canon.values()),
                       key=lambda e: (-score[e], order.index(e) if e in order else 99))
        prim = cands[0]
        huns = [h for e, hs in readings if canon[e] == prim for h in hs]
        common = [h for h in huns if not PROPER.match(h)] or huns
        # 대표 훈: 위키낱말사전 한국어 한자 훈음(대표 뜻 순서)이 있으면 그 음의 첫 훈,
        # 없으면 libhangul 에서 고유명사가 아닌 첫 훈 (libhangul 은 뜻 순서가 대표 순서가 아님)
        # "메/뫼" 처럼 여러 훈을 / 로 적은 것은 앞의 것, "깎다" 처럼 기본형으로 적은 것은 뺀다
        wk_h = [h.split("/")[0].strip() for h, e in wk.get(base, []) + (wk.get(c, []) if c != base else [])
                if (e == prim or e in dueum(prim) or prim in dueum(e)) and not VERB_FORM.search(h)]
        if wk_h:
            entry["hunum"] = f"{wk_h[0]} {prim}"
            entry["hun_source"] = "위키낱말사전"
            if entry["hunum"] not in entry["all_hunum"]:
                entry["all_hunum"].insert(0, entry["hunum"])
        else:
            entry["hunum"] = f"{common[0]} {prim}"
            entry["hun_source"] = "libhangul"
        entry["readings"] = {e: score[e] for e in cands}
        top = score[prim]
        multi = len(cands) > 1 and score[cands[1]] >= max(3, top * 0.2)
        entry["review"] = multi or not source.startswith(("직접", "구자체"))
        if not entry["ko_eum"]:
            entry["ko_eum"] = [prim]
    else:
        missing.append(entry)
    rows.append(entry)

# ---------- 사람이 검토한 수정 (hunum_overrides.csv) ----------
STATUS = {"유지": "검토완료", "수정": "검토완료", "제안": "제안"}
for r in rows:
    r["status"] = "자동" if r["hunum"] else "없음"
    r["note"] = ""
ov_path = os.path.join(OUT, "hunum_overrides.csv")
by_kanji = {r["kanji"]: r for r in rows}
if os.path.exists(ov_path):
    with open(ov_path, encoding="utf-8-sig", newline="") as f:
        for o in csv.DictReader(f):
            r = by_kanji.get(o["한자"])
            if r is None:
                print("WARN 상용한자가 아님:", o["한자"]); continue
            eum = o["대표훈음"].split()[-1]
            if r["ko_eum"] and eum not in r["ko_eum"]:
                print("WARN 음이 한국음 목록에 없음:", o["한자"], o["대표훈음"], r["ko_eum"])
            r["hunum"] = o["대표훈음"]
            if not r["ko_eum"]: r["ko_eum"] = [eum]
            r["note"] = o["메모"]
            r["status"] = STATUS[o["처리"]]
            r["review"] = False

# ---------- 출력 ----------
with open(os.path.join(OUT, "joyo_hunum.json"), "w", encoding="utf-8") as f:
    json.dump(rows, f, ensure_ascii=False, indent=1)

def grade_label(g): return f"{g}학년" if g and g <= 6 else "중학 이상"
HEAD = ["한자", "대표훈음", "상태", "메모", "한국음", "전체훈음", "훈음 출처", "학년", "획수",
        "빈도순위", "음독", "훈독", "영어뜻"]
def csv_row(r):
    status = "확인필요" if r["review"] else r["status"]
    return [r["kanji"], r["hunum"] or "", status, r["note"], "/".join(r["ko_eum"]),
            " / ".join(r["all_hunum"]), r["source"], grade_label(r["grade"]), r["strokes"],
            r["freq"] or "", "、".join(r["on"]), "、".join(r["kun"]), "; ".join(r["en"])]
with open(os.path.join(OUT, "joyo_hunum.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f); w.writerow(HEAD); [w.writerow(csv_row(r)) for r in rows]
with open(os.path.join(OUT, "missing_hunum.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["한자", "한국음(있으면)", "학년", "획수", "음독", "훈독", "영어뜻", "제안 훈음", "메모"])
    for r in missing:
        w.writerow([r["kanji"], "/".join(r["ko_eum"]), grade_label(r["grade"]), r["strokes"],
                    "、".join(r["on"]), "、".join(r["kun"]), "; ".join(r["en"]),
                    r["hunum"] or "", r["note"]])

cnt = collections.Counter(r["source"].split(" ")[0] for r in rows)
st = collections.Counter("확인필요" if r["review"] else r["status"] for r in rows)
stats = dict(total=len(rows), from_libhangul=len(rows) - len(missing), missing_in_sources=len(missing),
             by_source=dict(cnt), by_status=dict(st))
with open(os.path.join(OUT, "stats.json"), "w", encoding="utf-8") as f:
    json.dump(stats, f, ensure_ascii=False, indent=1)
print(json.dumps(stats, ensure_ascii=False))
print("missing:", "".join(r["kanji"] for r in missing))
