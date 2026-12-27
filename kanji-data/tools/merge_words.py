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

# JMdict 의 표시(ke_inf·re_inf·misc·pos)는 XML 엔티티(&oK; 등)라서, 파싱하면 설명문으로 풀려요.
# 설명문은 판마다 문구가 바뀔 수 있어서(예전 "out-dated kanji form" → 지금 "word containing out-dated kanji or kanji usage"),
# 파일 머리의 <!ENTITY 코드 "설명"> 선언을 읽어 설명문을 코드로 되돌려서 비교해요.
with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    head = f.read(1 << 20).decode("utf-8", "replace")
CODE = {d: c for c, d in re.findall(r'<!ENTITY (\S+) "(.*?)">', head)}
assert {"oK", "sK", "rK", "iK", "ik", "uk", "arch", "hist"} <= set(CODE.values()), "JMdict 엔티티 선언을 못 읽었어요"
def codes(el, tag): return {CODE.get(x.text, x.text) for x in el.findall(tag)}

cands = collections.defaultdict(list)   # (kanji, reading) -> [(score, word dict)]
rejected = collections.defaultdict(list)  # 옛 표기·드문 표기라서 뺀 단어 (빈 읽기 사유용)
n_entries = 0
with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "entry": continue
        n_entries += 1
        kebs = []
        for k in el.findall("k_ele"):
            kebs.append((k.findtext("keb"), set(ent_text(k, "ke_pri")), codes(k, "ke_inf")))
        rebs = []
        for r in el.findall("r_ele"):
            rebs.append((r.findtext("reb"), set(ent_text(r, "re_pri")), codes(r, "re_inf"),
                         set(ent_text(r, "re_restr")), r.find("re_nokanji") is not None))
        any_kpri = any(pri_score(kp) > 0 for _, kp, _ in kebs)
        senses = el.findall("sense")
        if not kebs or not senses: el.clear(); continue
        s0 = senses[0]
        misc0 = codes(s0, "misc")
        uk = "uk" in misc0
        is_exp = "exp" in codes(s0, "pos")
        bad_misc = bool(misc0 & BAD_MISC)
        for keb, kpri, kinf in kebs:
            bad_k = kinf & BAD_K                           # 옛 표기·드문 표기·검색용 표기·취음자 (上気 うわき, 岩乗 등)
            if not any(c in JOYO for c in keb): continue
            if len(keb) > 5: continue
            # 구절(様子を見る)·겹침말(見る見る) 은 빼요
            if is_exp or any(c in keb for c in "をがはへ"): continue
            if len(keb) % 2 == 0 and keb[:len(keb) // 2] == keb[len(keb) // 2:]: continue
            for reb, rpri, rinf, restr, nok in rebs:
                if nok or (restr and keb not in restr): continue
                bad = bad_k | (rinf & BAD_R)               # 빼되, 빈 읽기 사유를 적으려고 기록은 해요
                spec = furi.get((keb, reb))
                if not spec: continue
                segs = segments(keb, spec)
                score = pri_score(kpri | rpri)
                if not (kpri | rpri): continue             # 빈도 표시가 하나도 없는 단어는 안 써요
                                                           # (2등급 표시만 있는 단어는 점수 0 으로, 예외 후보로만 남아요)
                # 그 읽기 자체에 흔한 단어 표시가 있어야 해요 (海辺 かいへん·客観 かっかん 처럼 표시 없는 읽기는 빼요).
                # 표기도 같은 기준 (그 항목의 다른 표기에만 표시가 있으면 이 표기는 덜 쓰는 표기예요)
                strict = pri_score(rpri) > 0 and (pri_score(kpri) > 0 or not any_kpri)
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
                if bad:
                    for text, cl in info:
                        if text in JOYO and cl: rejected[(text, cl[0])].append(f"{keb} {reb}: {'·'.join(sorted(bad))}")
                    continue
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
                        cands[(text, cl[0])].append((score, reb, word, strict, bool(rpri)))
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
            all_pool = pool
            # 흔한 표시가 있는 표기·읽기만 써요. 그런 단어가 하나도 없을 때만, 읽기가 비지 않게
            # 표시 없는 단어 1개를 예외로 남기고 사유를 적어요 ("x").
            strict_pool = [c for c in pool if c[3]]
            # 예외로도 읽기에 빈도 표시가 하나도 없는 단어는 안 써요 (玄人 くろと: 표기는 흔하지만 보통 くろうと 로 읽어요).
            # 빈도 표시는 1등급(news1·ichi1·spec1·spec2·gai1)이 아니어도 돼요 (私 わたくし 는 ichi2)
            loose_pool = [c for c in pool if c[4]]
            limit = PER_READING
            if not strict_pool and extra.get((k, plain)):
                pool = []                                  # 직접 고른 단어가 있으면 그걸 써요
            elif not strict_pool:
                limit = 1
                pool = [(sc, rb, dict(w, x="이 읽기에 흔한 단어(1등급 표시) 표기·읽기가 없어서, 읽기에 빈도 표시가 있는 단어를 예외로 남김"), st, ro)
                        for sc, rb, w, st, ro in loose_pool]
            else:
                pool = strict_pool
            # 그 읽기의 기본꼴(見る·花)이 있으면 맨 앞에
            base = k + r.replace("-", "").partition(".")[2] if t == "kun" else None
            # 같은 단어는 한 글자 안에서 한 번만 (다만 기본꼴은 읽기마다: 入る いる / 入る はいる),
            # 같은 발음은 한 읽기 안에서 한 번만
            ws, rebs = [], set()
            for score, reb, w, *_ in sorted(pool, key=lambda x: (x[2]["f"] != base, -x[0], len(x[2]["f"]))):
                if reb in rebs or any(x["f"] == w["f"] for x in ws): continue
                if w["f"] in used and w["f"] != base: continue
                used.add(w["f"]); rebs.add(reb); ws.append(w)
                if len(ws) >= limit: break
            for w in extra.get((k, plain), []):
                if len(ws) >= PER_READING: break
                if w["f"] in used or w["y"] in rebs: continue
                used.add(w["f"]); rebs.add(w["y"]); ws.append(w)
            g = {"r": r, "t": t, "w": ws}
            rej = sorted({x for y in same for x in rejected.get((k, y), [])})
            if not ws and not all_pool and rej:
                g["gap"] = "후보가 모두 옛 표기·드문 표기라서 비움 (" + ", ".join(rej[:4]) + (" 등" if len(rej) > 4 else "") + ")"
                stats["readings_gap"] += 1
            if not ws and all_pool:
                # 후보는 있었지만 기준에 맞는 게 없어서 비운 읽기: 사유를 남겨요
                ex_w = sorted({f'{c[2]["f"]} {c[1]}' for c in all_pool})
                why = ("후보가 모두 이 한자의 다른 읽기에 이미 쓰여서 비움" if strict_pool or loose_pool
                       else f"후보 {len(ex_w)}개 모두 이 읽기에 빈도 표시가 없어서 비움")
                g["gap"] = why + " (" + ", ".join(ex_w[:4]) + (" 등" if len(ex_w) > 4 else "") + ")"
                stats["readings_gap"] += 1
            groups.append(g)
            stats["readings"] += 1
            if ws: stats["readings_with_words"] += 1
            for w in ws:
                stats["words"] += 1
                if w.get("x"): stats["words_exception"] += 1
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
