"""상용한자마다 읽기(음독·훈독)별 예시 단어를 뽑는다.
usage: python -I merge_words.py <받은 폴더> <kanji-data 폴더>

<받은 폴더> 에 필요한 것
  JMdict_e.gz           (EDRDG, 단어·읽기·영어뜻·빈도 표시)
  JmdictFurigana.txt    (Doublevil/JmdictFurigana, 단어의 글자별 읽기)
  kanjidic2.xml.gz, hanja.txt, unihan/   (훈음 때와 같은 자료)

출력: joyo_words.json
  {한자: [{"r": 읽기, "t": "on"|"kun", "w": [{"f": 단어, "s": [[글자, 후리가나]...],
                                              "ko": 한국어, "kt": "한자어"|"번역", "en": 영어}]}]}
  ko 는 음독으로만 읽는 한자어가 한국 한자어 사전(libhangul)에 같은 한자로 있을 때만 채워요.
  번역 파일(word_ko_overrides.csv)이 있으면 그 뜻을 우선 써요. 뜻이 "-" 인 단어는 예시에서 빼요.
  직접 고른 단어 파일(word_extra.csv)이 있으면 그 단어를 해당 읽기에 더해요
  (JMdict 에서 단어를 못 찾은 한자용, 후리가나는 [漢|かな] 표시).
"""
import collections, csv, gzip, json, os, re, sys
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT = sys.argv[1], sys.argv[2]
PER_READING = 4

def hira(s): return "".join(chr(ord(c) - 0x60) if "\u30a1" <= c <= "\u30f6" else c for c in s)
def is_kanji(c): return "\u3400" <= c <= "\u9fff" or "\uf900" <= c <= "\ufaff" or ord(c) >= 0x20000 or c == "々"

# ---------- 한자 읽기 (KANJIDIC2 전체) ----------
on_r, kun_r = {}, {}
with gzip.open(os.path.join(SRC, "kanjidic2.xml.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "character": continue
        c = el.findtext("literal")
        on_r[c] = [r.text for r in el.iter("reading") if r.get("r_type") == "ja_on"]
        kun_r[c] = [r.text for r in el.iter("reading") if r.get("r_type") == "ja_kun"]
        el.clear()

rows = json.load(open(os.path.join(OUT, "joyo_hunum.json"), encoding="utf-8"))
joyo = [r["kanji"] for r in rows]
JOYO = set(joyo)

VOICE = dict(zip("かきくけこさしすせそたちつてとはひふへほ", "がぎぐげござじずぜぞだぢづでどばびぶべぼ"))
HALF = dict(zip("はひふへほ", "ぱぴぷぺぽ"))
def variants(r):
    """연탁(か→が)·촉음(く→っ) 으로 바뀐 형태들"""
    out = [r]
    firsts = [r] + ([VOICE[r[0]] + r[1:]] if r and r[0] in VOICE else []) + ([HALF[r[0]] + r[1:]] if r and r[0] in HALF else [])
    for x in firsts:
        if x not in out: out.append(x)
        if len(x) > 1 and x[-1] in "くきつち":
            y = x[:-1] + "っ"
            if y not in out: out.append(y)
    return out

def classify(c, seg, after):
    """글자 c 를 seg 로 읽었을 때 어느 읽기인가 → (KANJIDIC 읽기, 'on'|'kun') 또는 None"""
    for exact in (True, False):
        for r in on_r.get(c, []):
            h = hira(r).replace("-", "")
            if (seg == h) if exact else (seg in variants(h)):
                return r, "on"
        cands = []
        for r in kun_r.get(c, []):
            stem, _, oku = r.replace("-", "").partition(".")
            if (seg == stem) if exact else (seg in variants(stem)):
                cands.append((r, oku))
        if cands:
            for r, oku in cands:          # 오쿠리가나까지 맞는 읽기를 먼저
                if oku and after.startswith(oku): return r, "kun"
            for r, oku in cands:
                if not oku: return r, "kun"
            for r, oku in cands:          # 生き方 처럼 동사가 명사꼴로 바뀐 경우 (きる → き)
                if len(oku) > 1 and after.startswith(oku[:-1]): return r, "kun"
            # 花見·見本 처럼 어간만 쓰는 단어: 오쿠리가나가 가장 짧은 기본 읽기(み.る)로
            return min(cands, key=lambda x: len(x[1]))[0], "kun"
    return None

# ---------- 후리가나 ----------
furi = {}
with open(os.path.join(SRC, "JmdictFurigana.txt"), encoding="utf-8-sig") as f:
    for line in f:
        p = line.rstrip("\n").split("|")
        if len(p) == 3: furi[(p[0], p[1])] = p[2]

def segments(word, spec):
    """'0:がい;1:ろ;2:じゅ' → [[글자, 읽기], ...] (가나 부분은 읽기 '')"""
    marks = {}
    for part in spec.split(";"):
        if not part: continue
        rng, _, rd = part.partition(":")
        a, _, b = rng.partition("-")
        a = int(a); b = int(b) if b else a
        marks[a] = (b, rd)
    out, i = [], 0
    while i < len(word):
        if i in marks:
            b, rd = marks[i]; out.append([word[i:b + 1], rd]); i = b + 1
        else:
            if out and out[-1][1] == "" : out[-1][0] += word[i]
            else: out.append([word[i], ""])
            i += 1
    return out

# ---------- 한국 한자어 (libhangul) ----------
lh_word = collections.defaultdict(list)
char_eum = collections.defaultdict(set)
with open(os.path.join(SRC, "hanja.txt"), encoding="utf-8") as f:
    for line in f:
        if line.startswith("#") or ":" not in line: continue
        p = line.rstrip("\n").split(":")
        if len(p) < 2: continue
        if len(p[1]) == 1 and len(p[0]) == 1:
            char_eum[p[1]].add(p[0])
        elif len(p[1]) > 1 and len(p[0]) == len(p[1]) and p[0] not in lh_word[p[1]]:
            lh_word[p[1]].append(p[0])
with open(os.path.join(SRC, "unihan", "Unihan_Readings.txt"), encoding="utf-8") as f:
    for line in f:
        if "\tkHangul\t" in line:
            cp, _, val = line.rstrip("\n").split("\t")
            for v in val.split(): char_eum[chr(int(cp[2:], 16))].add(v.split(":")[0])
def dueum(e):
    o = ord(e) - 0xAC00
    if not 0 <= o < 11172: return set()
    ini, med, fin = o // 588, (o % 588) // 28, o % 28
    mk = lambda i: chr(0xAC00 + i * 588 + med * 28 + fin)
    y = med in (2, 6, 7, 12, 17, 20)
    out = set()
    if ini == 5: out.add(mk(11 if y else 2))
    if ini == 2 and y: out.add(mk(11))
    return out
def consistent(hanja, hangul):
    for i, (h, e) in enumerate(zip(hanja, hangul)):
        ok = char_eum.get(h, set())
        if e in ok: continue
        if i == 0 and any(e in dueum(x) for x in ok): continue
        return False
    return True
old = {}
with open(os.path.join(SRC, "unihan", "Unihan_Variants.txt"), encoding="utf-8") as f:
    for line in f:
        if "\tkJapaneseOldVariant\t" in line:
            cp, _, val = line.rstrip("\n").split("\t")
            old[chr(int(cp[2:], 16))] = chr(int(val.split()[0][2:], 16))
for r in rows:                                    # 훈음 때 찾은 정자 (수동 매핑 포함)
    if r.get("base"): old.setdefault(r["kanji"], r["base"])
def korean_word(w):
    for cand in (w, "".join(old.get(c, c) for c in w)):
        rs = lh_word.get(cand)
        if not rs: continue
        good = [r for r in rs if consistent(cand, r)]
        if good:
            # libhangul 목록에는 녀자·리해처럼 두음법칙을 안 지킨 꼴도 있어서 첫 글자를 고쳐요 (여자·이해)
            d = dueum(good[0][0])
            return (min(d) + good[0][1:]) if d else good[0]
    return None

ko_over = {}
ov_path = os.path.join(OUT, "word_ko_overrides.csv")
if os.path.exists(ov_path):
    with open(ov_path, encoding="utf-8-sig", newline="") as f:
        for o in csv.DictReader(f):
            if o.get("한국어"): ko_over[(o["단어"], o["읽기"])] = o["한국어"]

# 직접 고른 단어: (한자, 점·대시 뺀 읽기) → [단어...]
extra = collections.defaultdict(list)
ex_path = os.path.join(OUT, "word_extra.csv")
if os.path.exists(ex_path):
    with open(ex_path, encoding="utf-8-sig", newline="") as f:
        for o in csv.DictReader(f):
            segs = [[m[0], m[1]] if m[0] else [m[2], ""]
                    for m in re.findall(r"\[([^|\]]+)\|([^\]]+)\]|([^\[]+)", o["후리가나"])]
            assert "".join(s[0] for s in segs) == o["단어"], o
            plain = o["읽기"].replace("-", "").replace(".", "")
            extra[(o["한자"], plain)].append({"f": o["단어"], "y": "".join(s[1] or s[0] for s in segs),
                                             "s": segs, "en": "", "ko": o["한국어"], "kt": "직접"})

# ---------- JMdict ----------
COMMON = {"news1", "ichi1", "spec1", "spec2", "gai1"}
BAD_K = {"rK", "sK", "iK", "oK", "io", "ateji"}
BAD_R = {"ok", "rk", "sk", "ik", "gikun"}
BAD_MISC = {"arch", "obs", "rare", "vulg", "X", "derog", "sens"}
def pri_score(tags):
    s = 0
    if tags & COMMON: s += 100
    for t in tags:
        m = re.match(r"nf(\d\d)", t)
        if m: s += 50 - int(m.group(1))
    if "ichi1" in tags: s += 10
    if "news1" in tags: s += 6
    if "spec1" in tags: s += 6
    return s

def ent_text(el, tag): return [x.text for x in el.findall(tag)]

cands = collections.defaultdict(list)   # (kanji, reading) -> [(score, word dict)]
n_entries = 0
with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "entry": continue
        n_entries += 1
        kebs = []
        for k in el.findall("k_ele"):
            inf = set(ent_text(k, "ke_inf"))
            kebs.append((k.findtext("keb"), set(ent_text(k, "ke_pri")), inf))
        rebs = []
        for r in el.findall("r_ele"):
            rebs.append((r.findtext("reb"), set(ent_text(r, "re_pri")), set(ent_text(r, "re_inf")),
                         set(ent_text(r, "re_restr")), r.find("re_nokanji") is not None))
        senses = el.findall("sense")
        if not kebs or not senses: el.clear(); continue
        s0 = senses[0]
        misc0 = set(ent_text(s0, "misc"))
        gloss = "; ".join(ent_text(s0, "gloss")[:3])
        uk = "word usually written using kana alone" in misc0
        is_exp = "expressions (phrases, clauses, etc.)" in ent_text(s0, "pos")
        bad_misc = any(m in misc0 for m in ("archaic", "obsolete term", "rare term", "vulgar expression or word",
                                            "rude or X-rated term (not displayed in educational software)",
                                            "derogatory", "sensitive"))
        for keb, kpri, kinf in kebs:
            if kinf & {"rarely used kanji form", "search-only kanji form", "irregular kanji usage",
                       "out-dated kanji form", "irregular okurigana usage", "ateji (phonetic) reading"} or kinf & BAD_K:
                continue
            if not any(c in JOYO for c in keb): continue
            if len(keb) > 5: continue
            # 구절(様子を見る)·겹침말(見る見る) 은 빼요
            if is_exp or any(c in keb for c in "をがはへ"): continue
            if len(keb) % 2 == 0 and keb[:len(keb) // 2] == keb[len(keb) // 2:]: continue
            for reb, rpri, rinf, restr, nok in rebs:
                if nok or (restr and keb not in restr): continue
                if rinf & {"out-dated or obsolete kana usage", "rarely used kana form", "search-only kana form",
                           "irregular kana usage", "gikun (meaning as reading) or jukujikun (special kanji reading)"} or rinf & BAD_R:
                    continue
                spec = furi.get((keb, reb))
                if not spec: continue
                segs = segments(keb, spec)
                score = pri_score(kpri | rpri)
                if score == 0: continue                    # 흔한 단어만
                if uk: score -= 60
                if bad_misc: continue
                score -= 3 * max(0, len(keb) - 2)          # 짧은 단어 우선
                if not is_kanji(keb[0]): score -= 40         # かいま見る 처럼 가나로 시작하는 말은 뒤로
                # 글자별 읽기 분류
                pos, info, all_on = 0, [], True
                for text, rd in segs:
                    if len(text) == 1 and is_kanji(text) and rd:
                        after = keb[pos + 1:]
                        cl = classify(text, rd, after)
                        info.append((text, cl))
                        if not cl or cl[1] != "on": all_on = False
                    elif any(is_kanji(c) for c in text):
                        info.append((text, None)); all_on = False   # 숙자훈 등
                    else:
                        all_on = False if text else all_on
                    pos += len(text)
                ko = ko_over.get((keb, reb))
                if ko == "-": continue                       # 뜻 칸이 "-" 면 예시에서 빼요 (드문 읽기 등)
                kt = "번역" if ko else None
                if not ko and all_on and all(is_kanji(c) for c in keb):
                    ko = korean_word(keb)
                    kt = "한자어" if ko else None
                # 영어 뜻은 이 표기·읽기에 쓸 수 있는 첫 뜻 (stagk·stagr 제한이 있는 뜻은 건너뛰어요)
                sk = next((x for x in senses
                           if (not ent_text(x, "stagk") or keb in ent_text(x, "stagk"))
                           and (not ent_text(x, "stagr") or reb in ent_text(x, "stagr"))), s0)
                word = {"f": keb, "y": reb, "s": segs, "en": "; ".join(ent_text(sk, "gloss")[:3])}
                if ko: word["ko"] = ko; word["kt"] = kt
                for text, cl in info:
                    if text in JOYO and cl:
                        cands[(text, cl[0])].append((score, reb, word))
        el.clear()

# ---------- 고르기 ----------
result, stats = {}, collections.Counter()
for k in joyo:
    groups, used = [], set()      # 한 글자 안에서 같은 단어·발음은 처음 나온 읽기에만
    for t, rs in (("on", on_r.get(k, [])), ("kun", kun_r.get(k, []))):
        merged = collections.OrderedDict()          # 점·대시를 뺀 발음 → 그 발음의 KANJIDIC 읽기들
        for r in rs:
            merged.setdefault(r.replace("-", "").replace(".", ""), []).append(r)
        for plain, same in merged.items():
            r = next((x for x in same if "." in x or not x.startswith("-")), same[0])
            pool = [c for x in same for c in cands.get((k, x), [])]
            # 그 읽기의 기본꼴(見る·花)이 있으면 맨 앞에
            base = k + r.replace("-", "").partition(".")[2] if t == "kun" else None
            # 같은 단어는 한 글자 안에서 한 번만 (다만 기본꼴은 읽기마다: 入る いる / 入る はいる),
            # 같은 발음은 한 읽기 안에서 한 번만
            ws, rebs = [], set()
            for score, reb, w in sorted(pool, key=lambda x: (x[2]["f"] != base, -x[0], len(x[2]["f"]))):
                if reb in rebs or any(x["f"] == w["f"] for x in ws): continue
                if w["f"] in used and w["f"] != base: continue
                used.add(w["f"]); rebs.add(reb); ws.append(w)
                if len(ws) >= PER_READING: break
            for w in extra.get((k, plain), []):
                if len(ws) >= PER_READING: break
                if w["f"] in used or w["y"] in rebs: continue
                used.add(w["f"]); rebs.add(w["y"]); ws.append(w)
            groups.append({"r": r, "t": t, "w": ws})
            stats["readings"] += 1
            if ws: stats["readings_with_words"] += 1
            for w in ws:
                stats["words"] += 1
                if w.get("ko"): stats["words_ko_" + w["kt"]] += 1
    result[k] = groups
    if not any(g["w"] for g in groups): stats["kanji_without_words"] += 1

with open(os.path.join(OUT, "joyo_words.json"), "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, separators=(",", ":"))

# 한국어 뜻이 없는 단어 목록 (번역용)
need = {}
for k, groups in result.items():
    for g in groups:
        for w in g["w"]:
            if not w.get("ko"):
                need.setdefault((w["f"], w["y"]), w["en"])
with open(os.path.join(OUT, "word_ko_todo.csv"), "w", encoding="utf-8-sig", newline="") as f:
    wr = csv.writer(f); wr.writerow(["단어", "읽기", "영어", "한국어"])
    for (wd, rd), en in need.items(): wr.writerow([wd, rd, en, ""])

stats["entries"] = n_entries
stats["unique_words_need_ko"] = len(need)
print(json.dumps(dict(stats), ensure_ascii=False))
size = os.path.getsize(os.path.join(OUT, "joyo_words.json"))
print(f"joyo_words.json {size/1024:.0f} KB")
