"""예시 단어와 대표음을 공개 사전과 다시 맞춰 보고, 단어마다 출처·상태를 적은 표를 만든다.
usage: python -I validate_words.py <받은 폴더> <kanji-data 폴더>

<받은 폴더> 에 필요한 것: JMdict_e.gz, kanjidic2.xml.gz, unihan/Unihan_Readings.txt (merge_words.py 와 같아요)

출력 (kanji-data 폴더)
  word_review.csv         예시 단어 하나에 한 줄: 뜻 출처, 상태, 의심 사유, JMdict 품사·뜻
  validation_summary.txt  개수 요약과 대표음 대조 결과

데이터는 고치지 않아요. 고칠 뜻은 word_ko_overrides.csv 에 넣고 merge_words.py 를 다시 돌려요.

상태
  manual         word_extra.csv 에 직접 넣은 단어
  auto_matched   한국 한자어를 자동으로 맞춘 뜻 (영어 뜻과 대조 검토 끝남)
  ai_translated  영어 뜻을 보고 옮기거나 고쳐 넣은 뜻 (word_ko_overrides.csv)
  needs_review   아래 자동 검사에 걸린 단어. 사람이 보고 판단해야 해요
  verified 는 쓰지 않아요. 한국어 뜻을 대조할 공개 일한사전이 없어서, 사람이 직접 확인한 것만 그렇게 부를 수 있어요.
"""
import collections, csv, gzip, json, os, sys
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT = sys.argv[1], sys.argv[2]

# ---------- 지금 데이터 ----------
words = json.load(open(os.path.join(OUT, "joyo_words.json"), encoding="utf-8"))
uniq = collections.OrderedDict()          # (단어, 읽기) → 정보
for k, groups in words.items():
    for g in groups:
        for w in g["w"]:
            u = uniq.setdefault((w["f"], w["y"]), {"w": w, "kanji": []})
            if k not in u["kanji"]: u["kanji"].append(k)
memo = {}
with open(os.path.join(OUT, "word_ko_overrides.csv"), encoding="utf-8-sig", newline="") as f:
    for o in csv.DictReader(f): memo[(o["단어"], o["읽기"])] = o.get("메모", "")
checked = {}                               # 검사에 걸렸지만 보고 나서 그대로 두기로 한 단어
ck_path = os.path.join(OUT, "word_checked.csv")
if os.path.exists(ck_path):
    with open(ck_path, encoding="utf-8-sig", newline="") as f:
        for o in csv.DictReader(f): checked[(o["단어"], o["읽기"])] = o.get("메모", "")

# ---------- JMdict: 단어마다 쓸 수 있는 뜻 (stagk·stagr 제한 반영) ----------
need = set(uniq)
need_f = {f for f, _ in need}
found = collections.defaultdict(list)      # (단어, 읽기) → 사전 항목마다 [(품사들, 분야·표시들, 영어)]
raw0 = collections.defaultdict(list)       # 항목마다 맨 첫 뜻 (제한 무시)
with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "entry": continue
        kebs = [k.findtext("keb") for k in el.findall("k_ele")]
        if not any(k in need_f for k in kebs):
            el.clear(); continue
        rebs = []
        for r in el.findall("r_ele"):
            rebs.append((r.findtext("reb"), [x.text for x in r.findall("re_restr")]))
        pos = []
        senses = []
        for s in el.findall("sense"):
            p = [x.text for x in s.findall("pos")] or pos     # 품사가 없으면 앞 뜻의 품사를 이어 써요
            pos = p
            tags = [x.text for x in s.findall("misc")] + [x.text for x in s.findall("field")]
            senses.append((p, tags, "; ".join(x.text for x in s.findall("gloss")[:3]),
                           [x.text for x in s.findall("stagk")], [x.text for x in s.findall("stagr")]))
        for keb in kebs:
            for reb, restr in rebs:
                key = (keb, reb)
                if key not in need or (restr and keb not in restr): continue
                ok = [(p, t, g) for p, t, g, sk, sr in senses if (not sk or keb in sk) and (not sr or reb in sr)]
                if ok:
                    found[key].append(ok); raw0[key].append(senses[0][2])
        el.clear()

# ---------- 품사와 한국어 뜻 꼴 ----------
VERB = ("Godan verb", "Ichidan verb", "Kuru verb", "suru verb", "Nidan verb", "Yodan verb", "irregular", "su verb")
def kind(p):
    if any(x.startswith(VERB) for x in p): return "동사"
    if any(x.startswith("adjective (keiyoushi)") for x in p): return "い형용사"
    if any(x.startswith("adjectival nouns") for x in p): return "な형용사"
    if any(x.startswith("adverb") for x in p): return "부사"
    if any(x.startswith("noun") for x in p): return "명사"
    return "기타"
def toks(s): return [t.strip() for t in s.replace("(", "·").replace(")", "").split("·") if t.strip()]
SPECIAL = {"Buddhism", "Buddhist term", "sumo term", "archaic", "obsolete term", "dated term", "historical term",
           "rare term", "abbreviation", "honorific or respectful (sonkeigo) language", "humble (kenjougo) language",
           "baseball", "mahjong", "shogi", "go (game)", "law", "medicine", "Christianity", "Shinto"}

rows, cnt, why_cnt = [], collections.Counter(), collections.Counter()
for (f, y), u in uniq.items():
    w = u["w"]; ko = w.get("ko", ""); kt = w.get("kt", "")
    st = {"직접": "manual", "한자어": "auto_matched", "번역": "ai_translated"}.get(kt, "needs_review")
    why = []
    # 1) 표기·후리가나: 글자를 이어 붙이면 단어·읽기가 되나
    if "".join(s[0] for s in w["s"]) != f or "".join(s[1] or s[0] for s in w["s"]) != y:
        why.append("후리가나가 단어·읽기와 맞지 않음")
    # 같은 표기·읽기가 여러 사전 항목(보통 단어 + 작품·회사 이름 등)에 있으면, 앱이 쓴 영어 뜻이 나온 항목을 골라요
    cands = found.get((f, y), [])
    ss = next((e for e in cands if e[0][2] == w.get("en")), None)
    if ss is None:
        i = next((i for i, g in enumerate(raw0.get((f, y), [])) if g == w.get("en")), None)
        if i is not None:
            ss = cands[i]
            # 2) 앱의 영어 뜻이 다른 표기·읽기에만 쓰는 뜻이었음
            why.append("영어 첫 뜻이 이 표기·읽기에 해당하지 않음")
        elif cands:
            ss = cands[0]
            if kt != "직접": why.append("앱의 영어 뜻을 JMdict에서 못 찾음")
        else:
            ss = []
            if kt != "직접": why.append("JMdict에서 이 표기·읽기를 못 찾음")
    if ss:
        p0, t0, g0 = ss[0]
        # 3) 품사와 뜻 꼴
        kd, ts = kind(p0), toks(ko)
        ends = [t.endswith("다") for t in ts]
        pred = [t.endswith(("하다", "되다", "지다", "시키다", "당하다", "이다")) for t in ts]   # 바다·마다 같은 명사는 빼요
        allk = {kind(p) for p, _, _ in ss}
        if kd in ("동사", "い형용사") and ts and not any(ends):
            why.append(f"{kd}인데 뜻이 '-다'꼴이 아님")
        elif kd in ("명사", "부사") and ts and all(pred) and not ({"동사", "い형용사"} & allk) \
                and not any("suru" in x for x in p0):
            why.append(f"{kd}인데 뜻이 모두 '-다'꼴")
        # 4) 첫 뜻이 특수한 분야·옛말이고 뒤에 일반 뜻이 있음
        if set(t0) & SPECIAL and any(not (set(t) & SPECIAL) for _, t, _ in ss[1:]):
            why.append("첫 뜻이 특수 분야·옛말이고 일반 뜻이 뒤에 있음")
    if why:
        for x in why: why_cnt[x] += 1
        if (f, y) in checked: why = ["(검토함) " + x for x in why]
        else: st = "needs_review"
    cnt[st] += 1
    rows.append([f, y, "".join(f"[{a}|{b}]" if b and b != a else a for a, b in w["s"]), " ".join(u["kanji"]),
                 ko, {"직접": "word_extra.csv", "한자어": "libhangul 한국 한자어", "번역": "word_ko_overrides.csv"}.get(kt, ""),
                 st, " / ".join(why),
                 " ; ".join(ss[0][0]) if ss else "", ss[0][2] if ss else w.get("en", ""),
                 " | ".join(g for _, _, g in ss[1:4]), memo.get((f, y), ""),
                 "word_extra.csv" if kt == "직접" else "JMdict + JmdictFurigana"])

with open(os.path.join(OUT, "word_review.csv"), "w", encoding="utf-8-sig", newline="") as fo:
    wr = csv.writer(fo, lineterminator="\n")
    wr.writerow(["단어", "읽기", "후리가나", "나온 한자", "한국어 뜻", "뜻 출처", "상태", "의심 사유",
                 "JMdict 품사", "JMdict 첫 뜻", "JMdict 다른 뜻", "메모", "표기·읽기 출처"])
    wr.writerows(rows)

# ---------- 대표음 대조: KANJIDIC2 korean_h · Unihan kHangul ----------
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
kd_ko = collections.defaultdict(set)
with gzip.open(os.path.join(SRC, "kanjidic2.xml.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "character": continue
        c = el.findtext("literal")
        kd_ko[c] = {r.text for r in el.iter("reading") if r.get("r_type") == "korean_h"}
        el.clear()
uh_ko = collections.defaultdict(set)
with open(os.path.join(SRC, "unihan", "Unihan_Readings.txt"), encoding="utf-8") as f:
    for line in f:
        if "\tkHangul\t" in line:
            cp, _, val = line.rstrip("\n").split("\t")
            uh_ko[chr(int(cp[2:], 16))] = {v.split(":")[0] for v in val.split()}
hun = json.load(open(os.path.join(OUT, "joyo_hunum.json"), encoding="utf-8"))
eum_bad, eum_ok = [], 0
for r in hun:
    eum = r["hunum"].split()[-1] if r.get("hunum") else ""
    cs = [r["kanji"]] + ([r["base"]] if r.get("base") else [])
    ref = set().union(*(kd_ko[c] | uh_ko[c] for c in cs))
    ok = eum in ref or any(eum in dueum(x) for x in ref)
    if ok: eum_ok += 1
    else: eum_bad.append(f"{r['kanji']} {r['hunum']}  사전: {'·'.join(sorted(ref)) or '없음'}")

src = collections.Counter(u["w"].get("kt", "") for u in uniq.values())
with open(os.path.join(OUT, "validation_summary.txt"), "w", encoding="utf-8", newline="\n") as fo:
    p = lambda *a: print(*a, file=fo)
    p("예시 단어 검사 요약 (validate_words.py)")
    p("=" * 40)
    p(f"예시 단어: 한자별 {sum(len(g['w']) for gs in words.values() for g in gs):,}개, 서로 다른 단어(표기+읽기) {len(uniq):,}개")
    p(f"JMdict에서 찾은 단어: {sum(1 for k in uniq if found.get(k)):,}개 (직접 넣은 단어 {src['직접']}개도 JMdict에 있지만 '흔한 단어' 표시가 없어서 따로 골랐어요)")
    p("")
    p("뜻 출처")
    p(f"  한국 한자어 자동 (auto_matched 후보): {src['한자어']:,}")
    p(f"  영어 뜻 번역·고친 뜻 (ai_translated 후보): {src['번역']:,}")
    p(f"  직접 넣은 단어 (manual 후보): {src['직접']:,}")
    p("")
    p("상태 (word_review.csv)")
    for k in ("auto_matched", "ai_translated", "manual", "needs_review"): p(f"  {k}: {cnt[k]:,}")
    p("  verified: 0 (사람이 직접 확인한 단어만 붙여요)")
    p("")
    p(f"의심 사유 (한 단어에 여러 개일 수 있어요. 그중 {sum(1 for k in uniq if k in checked)}개는 보고 나서 그대로 두기로 함: word_checked.csv)")
    for k, v in why_cnt.most_common(): p(f"  {k}: {v:,}")
    p("")
    p(f"대표음 대조 (KANJIDIC2 korean_h · Unihan kHangul, 구자체 포함, 두음법칙 허용): 일치 {eum_ok:,} / {len(hun):,}")
    for x in eum_bad: p("  " + x)
    p("  (枠는 일본에서 만든 한자라 한국 사전에 음이 없어요. 樺의 음을 빌려 쓰는 관례를 따랐어요)" if any(x.startswith("枠") for x in eum_bad) else "")
print(json.dumps({"words": len(uniq), "found": sum(1 for k in uniq if found.get(k)), **cnt, "why": dict(why_cnt), "eum_bad": len(eum_bad)}, ensure_ascii=False))
