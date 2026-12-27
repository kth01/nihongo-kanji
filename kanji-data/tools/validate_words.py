"""예시 단어와 대표음을 공개 사전과 다시 맞춰 보고, 단어마다 출처·상태를 적은 표를 만든다.
usage: python -I validate_words.py <받은 폴더> <kanji-data 폴더>

<받은 폴더> 에 필요한 것: JMdict_e.gz, kanjidic2.xml.gz, unihan/Unihan_Readings.txt (merge_words.py 와 같아요)

출력 (kanji-data 폴더, 돌릴 때마다 지금 데이터 기준으로 새로 써요)
  word_review.csv          예시 단어 하나에 한 줄: 뜻 출처, 상태, 읽기 판정, 의심 사유, JMdict 품사·뜻
  reading_error.csv        읽기·표기 문제: 예외로 남긴 단어, 비운 읽기와 사유, 기준에 안 맞는 단어
  translation_review.csv   한국어 뜻 검토 대상: 자동 검사에 걸린 단어, 첫 뜻이 역사·옛말인 단어, 고유명사 뜻이 있는 단어
  validation_summary.txt   개수 요약, 무결성 검사, 대표음 대조 결과

데이터는 고치지 않아요. 고칠 뜻은 word_ko_overrides.csv 에 넣고 merge_words.py 를 다시 돌려요.
검사에 걸렸지만 보고 나서 그대로 두기로 한 단어는 word_checked.csv 에 적어요 (검토자 칸: AI 또는 사람).

상태 (한 단어에 하나)
  manual          word_extra.csv 에 직접 넣은 단어
  auto_matched    한국 한자어를 자동으로 맞춘 뜻 (영어 뜻과 대조 검토 끝남)
  ai_translated   영어 뜻과 품사를 보고 AI 가 옮기거나 고쳐 넣은 뜻 (word_ko_overrides.csv)
  ai_reviewed     자동 검사에 걸려서 AI 가 사전 뜻과 대조해 보고 그대로 두거나 고친 단어 (word_checked.csv, 검토자 AI)
  human_reviewed  사람이 사전과 직접 확인한 단어 (word_checked.csv, 검토자 사람). 자동 검사를 통과했다고 붙이지 않아요
  needs_review    자동 검사에 걸렸는데 아직 아무도 안 본 단어
"""
import collections, csv, gzip, json, os, re, sys
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
SRC, OUT = sys.argv[1], sys.argv[2]

# merge_words.py 와 같은 기준이에요. 검사 기준을 바꿀 때는 두 파일을 함께 바꿔요
COMMON = {"news1", "ichi1", "spec1", "spec2", "gai1"}
BAD_K = {"rK", "sK", "iK", "oK", "io", "ateji"}
BAD_R = {"ok", "rk", "sk", "ik", "gikun"}
def pri_score(tags):
    return (100 if tags & COMMON else 0) + sum(50 - int(m.group(1)) for t in tags for m in [re.match(r"nf(\d\d)", t)] if m)

with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    head = f.read(1 << 20).decode("utf-8", "replace")
CODE = {d: c for c, d in re.findall(r'<!ENTITY (\S+) "(.*?)">', head)}
DESC = {c: d for d, c in CODE.items()}
def codes(el, tag): return {CODE.get(x.text, x.text) for x in el.findall(tag)}

# ---------- 지금 데이터 ----------
words = json.load(open(os.path.join(OUT, "joyo_words.json"), encoding="utf-8"))
hun = json.load(open(os.path.join(OUT, "joyo_hunum.json"), encoding="utf-8"))
uniq = collections.OrderedDict()          # (단어, 읽기) → 정보
for k, groups in words.items():
    for g in groups:
        for w in g["w"]:
            u = uniq.setdefault((w["f"], w["y"]), {"w": w, "kanji": [], "slots": []})
            if k not in u["kanji"]: u["kanji"].append(k)
            u["slots"].append(f"{k} {g['r']}")
            if w.get("x"): u["w"] = w        # 예외 표시는 어느 칸에서든 남겨요
memo = {}
with open(os.path.join(OUT, "word_ko_overrides.csv"), encoding="utf-8-sig", newline="") as f:
    for o in csv.DictReader(f): memo[(o["단어"], o["읽기"])] = o.get("메모", "")
checked = {}
ck_path = os.path.join(OUT, "word_checked.csv")
if os.path.exists(ck_path):
    with open(ck_path, encoding="utf-8-sig", newline="") as f:
        for o in csv.DictReader(f): checked[(o["단어"], o["읽기"])] = o

# ---------- JMdict: 단어마다 그 표기·읽기에 쓸 수 있는 뜻과 표시 ----------
need = set(uniq)
need_f = {f for f, _ in need}
found = collections.defaultdict(list)      # (단어, 읽기) → 사전 항목마다 {senses, raw0, kinf, rinf, kpri, rpri, any_kpri}
with gzip.open(os.path.join(SRC, "JMdict_e.gz")) as f:
    for _, el in ET.iterparse(f):
        if el.tag != "entry": continue
        kels = el.findall("k_ele")
        if not any(k.findtext("keb") in need_f for k in kels):
            el.clear(); continue
        any_kpri = any(pri_score({x.text for x in k.findall("ke_pri")}) > 0 for k in kels)
        pos, senses = set(), []
        for s in el.findall("sense"):
            p = codes(s, "pos") or pos                         # 품사가 없으면 앞 뜻의 품사를 이어 써요
            pos = p
            senses.append((p, codes(s, "misc") | codes(s, "field") | codes(s, "dial"),
                           "; ".join(x.text for x in s.findall("gloss")[:3]),
                           [x.text for x in s.findall("stagk")], [x.text for x in s.findall("stagr")]))
        for k in kels:
            keb = k.findtext("keb")
            for r in el.findall("r_ele"):
                reb = r.findtext("reb"); restr = [x.text for x in r.findall("re_restr")]
                if (keb, reb) not in need or (restr and keb not in restr): continue
                ok = [(p, t, g) for p, t, g, sk, sr in senses if (not sk or keb in sk) and (not sr or reb in sr)]
                if ok:
                    found[(keb, reb)].append({"senses": ok, "raw0": senses[0][2], "kinf": codes(k, "ke_inf"),
                                              "rinf": codes(r, "re_inf"), "kpri": {x.text for x in k.findall("ke_pri")},
                                              "rpri": {x.text for x in r.findall("re_pri")}, "any_kpri": any_kpri})
        el.clear()

# ---------- 품사와 한국어 뜻 꼴 ----------
def kind(p):
    # 동사 활용 표시 (v1·v5r·vk·vs-i 등). vt·vi(타동·자동)와 vs(する를 붙이는 명사)는 동사로 보지 않아요
    if any(re.match(r"v(1|2|4|5|k|n|r|z|s-i|s-s)", x) for x in p): return "동사"
    if "adj-i" in p or "adj-ix" in p: return "い형용사"
    if "adj-na" in p: return "な형용사"
    if any(x.startswith("adv") for x in p): return "부사"
    if any(x.startswith("n") for x in p): return "명사"
    return "기타"
def toks(s): return [t.strip() for t in s.replace("(", "·").replace(")", "").split("·") if t.strip()]
SPECIAL = {"Buddh", "sumo", "arch", "obs", "dated", "hist", "rare", "abbr", "hon", "hum", "baseb", "mahj", "shogi",
           "go", "law", "med", "Christn", "Shinto"}
OLD = {"hist", "arch", "obs", "dated"}
NAME = {"surname", "place", "person", "company", "work", "organization", "product", "given", "unclass", "group",
        "ship", "station", "char", "creat", "dei", "ev", "fict", "leg", "myth", "obj", "oth", "relig", "serv"}
def tagtxt(t): return "·".join(sorted(t))

rows, r_err, t_rev = [], [], []
cnt, why_cnt, rd_cnt = collections.Counter(), collections.Counter(), collections.Counter()
for (f, y), u in uniq.items():
    w = u["w"]; ko = w.get("ko", ""); kt = w.get("kt", "")
    st = {"직접": "manual", "한자어": "auto_matched", "번역": "ai_translated"}.get(kt, "needs_review")
    src = {"직접": "word_extra.csv", "한자어": "libhangul 한국 한자어", "번역": "word_ko_overrides.csv"}.get(kt, "")
    why, rwhy = [], []
    # 1) 표기·후리가나: 글자를 이어 붙이면 단어·읽기가 되나
    if "".join(s[0] for s in w["s"]) != f or "".join(s[1] or s[0] for s in w["s"]) != y:
        rwhy.append("후리가나가 단어·읽기와 맞지 않음")
    # 같은 표기·읽기가 여러 사전 항목(보통 단어 + 작품·회사 이름 등)에 있으면, 앱이 쓴 영어 뜻이 나온 항목을 골라요
    cands = found.get((f, y), [])
    e = next((e for e in cands if e["senses"][0][2] == w.get("en")), None)
    if e is None:
        e = next((e for e in cands if e["raw0"] == w.get("en")), None)
        if e is not None: why.append("영어 첫 뜻이 이 표기·읽기에 해당하지 않음")
        elif cands:
            e = cands[0]
            if kt != "직접": why.append("앱의 영어 뜻을 JMdict에서 못 찾음")
        elif kt != "직접": rwhy.append("JMdict에서 이 표기·읽기를 못 찾음")
    ss = e["senses"] if e else []
    # 2) 읽기·표기 기준 (merge_words.py 와 같은 기준을 따로 다시 계산해요)
    judge = "직접 고른 단어" if kt == "직접" else "흔한 표기·읽기"
    if e and kt != "직접":
        bad = (e["kinf"] & BAD_K) | (e["rinf"] & BAD_R)
        if bad: rwhy.append("옛 표기·드문 표기: " + ", ".join(f"{c}({DESC.get(c, c)})" for c in sorted(bad)))
        strict = pri_score(e["rpri"]) > 0 and (pri_score(e["kpri"]) > 0 or not e["any_kpri"])
        if not strict:
            if w.get("x") and e["rpri"]: judge = "예외 허용"
            else: rwhy.append("이 표기·읽기에 흔한 단어 표시가 없음")
    if rwhy: judge = "오류"
    rd_cnt[judge] += 1
    if judge in ("예외 허용", "오류"):
        r_err.append([f, y, " / ".join(u["slots"]), "그대로 둠 (예외)" if judge == "예외 허용" else "교체 필요", ko, "",
                      "예외: 1등급 빈도 표시가 없는 표기·읽기" if judge == "예외 허용" else " / ".join(rwhy),
                      w.get("x", "") or "merge_words.py 기준 위반",
                      f"JMdict 표시: 표기 {tagtxt(e['kpri']) or '없음'} / 읽기 {tagtxt(e['rpri']) or '없음'}" if e else "JMdict",
                      "예외 허용" if judge == "예외 허용" else "needs_review"])
    # 3) 품사와 뜻 꼴
    if ss:
        p0, t0, g0 = ss[0]
        kd, ts = kind(p0), toks(ko)
        ends = [t.endswith("다") for t in ts]
        pred = [t.endswith(("하다", "되다", "지다", "시키다", "당하다", "이다")) for t in ts]   # 바다·마다 같은 명사는 빼요
        allk = {kind(p) for p, _, _ in ss}
        if kd in ("동사", "い형용사") and ts and not any(ends):
            why.append(f"{kd}인데 뜻이 '-다'꼴이 아님")
        elif kd in ("명사", "부사") and ts and all(pred) and not ({"동사", "い형용사"} & allk) and "vs" not in p0:
            why.append(f"{kd}인데 뜻이 모두 '-다'꼴")
        # 4) 첫 뜻이 특수한 분야·옛말이고 뒤에 일반 뜻이 있음 (대표 의미를 잘못 골랐을 수 있어요)
        if t0 & SPECIAL and any(not (t & SPECIAL) for _, t, _ in ss[1:]):
            why.append("첫 뜻이 특수 분야·옛말이고 일반 뜻이 뒤에 있음")
    for x in rwhy + why: why_cnt[x.split(":")[0]] += 1
    ck = checked.get((f, y))
    if why or rwhy:
        if ck:
            st = "human_reviewed" if ck.get("검토자", "AI") == "사람" else "ai_reviewed"
            why = ["(검토함) " + x for x in why]
        else: st = "needs_review"
    elif ck:                                   # 검토 이력이 있으면 지금 검사에 안 걸려도 검토 상태로 둬요
        st = "human_reviewed" if ck.get("검토자") == "사람" else "ai_reviewed"
    cnt[st] += 1
    # 뜻 검토 대상: 자동 검사에 걸린 단어 + 첫 뜻이 역사·옛말 + 고유명사 뜻이 있는 단어
    rev = []
    if why: rev.append(" / ".join(why))
    if ss and ss[0][1] & OLD: rev.append("첫 뜻이 " + tagtxt(ss[0][1] & OLD))
    if any(t & NAME for _, t, _ in ss): rev.append("고유명사 뜻 있음 (" + tagtxt(set().union(*(t & NAME for _, t, _ in ss))) + ")")
    if rev:
        main, _, sub = ko.partition("·")
        t_rev.append([f, y, main, sub, tagtxt(ss[0][0]) if ss else "", " | ".join(f"[{tagtxt(t)}] {g}" if t else g for _, t, g in ss[:4]),
                      " / ".join(rev), st, src, (ck or {}).get("메모", "") or memo.get((f, y), "")])
    rows.append([f, y, "".join(f"[{a}|{b}]" if b and b != a else a for a, b in w["s"]), " ".join(u["kanji"]),
                 ko, src, st, judge, " / ".join(rwhy + why), tagtxt(ss[0][0]) if ss else "", ss[0][2] if ss else w.get("en", ""),
                 " | ".join(g for _, _, g in ss[1:4]), (ck or {}).get("메모", "") or memo.get((f, y), ""),
                 "word_extra.csv" if kt == "직접" else "JMdict + JmdictFurigana"])

# 비운 읽기 (merge_words.py 가 사유를 적어 둬요)
gaps = [(k, g["r"], g["gap"]) for k, gs in words.items() for g in gs if not g["w"] and g.get("gap")]
for k, r, why in gaps:
    r_err.append(["(없음)", "", f"{k} {r}", "비워 둠", "", "", "빈 읽기", why, "JMdict 빈도 표시", "빈 읽기"])

def write(name, header, data):
    with open(os.path.join(OUT, name), "w", encoding="utf-8-sig", newline="") as fo:
        wr = csv.writer(fo, lineterminator="\n"); wr.writerow(header); wr.writerows(data)
write("word_review.csv", ["단어", "읽기", "후리가나", "나온 한자", "한국어 뜻", "뜻 출처", "상태", "읽기 판정", "의심 사유",
                          "JMdict 품사", "JMdict 첫 뜻", "JMdict 다른 뜻", "메모", "표기·읽기 출처"], rows)
write("reading_error.csv", ["원본 단어", "원본 읽기", "한자·읽기 칸", "수정 제안", "원본 한국어 뜻", "수정 한국어 뜻",
                            "오류 유형", "수정 근거", "출처", "검증 상태"], r_err)
write("translation_review.csv", ["단어", "읽기", "대표 의미", "보조 의미", "JMdict 품사", "JMdict 뜻 (표시)",
                                 "검토 사유", "상태", "뜻 출처", "메모"], t_rev)

# ---------- 무결성 검사 ----------
joyo = [r["kanji"] for r in hun]
integ = []
integ.append(("상용한자", f"{len(joyo):,}자 (joyo_words.json {len(words):,}자)", len(joyo) == len(words) == 2136))
no_words = [k for k in joyo if not any(g["w"] for g in words.get(k, []))]
integ.append(("예시 단어가 없는 한자", f"{len(no_words)}자 {''.join(no_words)}", not no_words))
dup = [(k, w["f"]) for k, gs in words.items() for c in [collections.Counter(w["f"] for g in gs for w in g["w"])]
       for w in [{"f": x} for x, n in c.items() if n > 1]]
base_dup = [(k, f) for k, f in dup if f == k or any(f == k + (g["r"].partition(".")[2]) for g in words[k])]
integ.append(("한 한자 안에서 겹친 단어", f"{len(dup)}개 (그중 기본꼴 {len(base_dup)}개는 읽기마다 일부러 둠: 入る いる/はいる 등)",
              len(dup) == len(base_dup)))
same_slot = sum(1 for gs in words.values() for g in gs for c in [collections.Counter(w["y"] for w in g["w"])] for n in c.values() if n > 1)
integ.append(("한 읽기 안에서 같은 발음이 겹친 단어", f"{same_slot}개", same_slot == 0))
no_ko = [k for k, u in uniq.items() if not u["w"].get("ko")]
integ.append(("한국어 뜻이 없는 단어", f"{len(no_ko)}개", not no_ko))
bad_furi = sum(1 for r in rows if "후리가나" in r[8])
integ.append(("후리가나 연결이 틀린 단어", f"{bad_furi}개", bad_furi == 0))
bad_read = sum(1 for r in rows if r[7] == "오류")
integ.append(("읽기·표기 기준에 안 맞는 단어 (예외 아님)", f"{bad_read}개", bad_read == 0))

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
        kd_ko[el.findtext("literal")] = {r.text for r in el.iter("reading") if r.get("r_type") == "korean_h"}
        el.clear()
uh_ko = collections.defaultdict(set)
with open(os.path.join(SRC, "unihan", "Unihan_Readings.txt"), encoding="utf-8") as f:
    for line in f:
        if "\tkHangul\t" in line:
            cp, _, val = line.rstrip("\n").split("\t")
            uh_ko[chr(int(cp[2:], 16))] = {v.split(":")[0] for v in val.split()}
eum_bad, eum_ok = [], 0
for r in hun:
    eum = r["hunum"].split()[-1] if r.get("hunum") else ""
    cs = [r["kanji"]] + ([r["base"]] if r.get("base") else [])
    ref = set().union(*(kd_ko[c] | uh_ko[c] for c in cs))
    if eum in ref or any(eum in dueum(x) for x in ref): eum_ok += 1
    else: eum_bad.append(f"{r['kanji']} {r['hunum']}  사전: {'·'.join(sorted(ref)) or '없음'}")

src = collections.Counter(u["w"].get("kt", "") for u in uniq.values())
slots = sum(len(g["w"]) for gs in words.values() for g in gs)
n_read = sum(len(gs) for gs in words.values()); n_read_w = sum(1 for gs in words.values() for g in gs if g["w"])
with open(os.path.join(OUT, "validation_summary.txt"), "w", encoding="utf-8", newline="\n") as fo:
    p = lambda *a: print(*a, file=fo)
    p("예시 단어 검사 요약 (validate_words.py)")
    p("=" * 40)
    p(f"예시 단어: 한자별 {slots:,}개, 서로 다른 단어(표기+읽기) {len(uniq):,}개")
    p(f"단어가 있는 읽기 / 전체 읽기: {n_read_w:,} / {n_read:,}")
    p(f"JMdict에서 찾은 단어: {sum(1 for k in uniq if found.get(k)):,}개 (직접 넣은 단어 {src['직접']}개는 따로 골랐어요)")
    p("")
    p("뜻 출처 (서로 다른 단어 기준)")
    p(f"  한국 한자어 자동: {src['한자어']:,}")
    p(f"  영어 뜻·품사를 보고 옮기거나 고친 뜻: {src['번역']:,}")
    p(f"  직접 넣은 단어: {src['직접']:,}")
    p("")
    p("상태 (word_review.csv)")
    for k in ("auto_matched", "ai_translated", "manual", "ai_reviewed", "human_reviewed", "needs_review"): p(f"  {k}: {cnt[k]:,}")
    p("  (human_reviewed 는 사람이 직접 확인한 단어만이에요. 자동 검사 통과나 AI 검토로는 붙지 않아요)")
    p("")
    p("읽기 판정 (word_review.csv)")
    for k in ("흔한 표기·읽기", "예외 허용", "직접 고른 단어", "오류"): p(f"  {k}: {rd_cnt[k]:,}")
    p(f"  비운 읽기 (사유 기록): {len(gaps):,}")
    p("  예외 허용: 그 읽기에 1등급 빈도 표시가 있는 단어가 없어서, 읽기에 빈도 표시가 있는 단어 1개를 남김 (reading_error.csv)")
    p("")
    p(f"자동 검사에 걸린 사유 (한 단어에 여러 개일 수 있어요. 검토 이력: word_checked.csv {len(checked)}개)")
    for k, v in why_cnt.most_common(): p(f"  {k}: {v:,}")
    p(f"뜻 검토 대상 (translation_review.csv): {len(t_rev):,}개")
    p("")
    p("무결성 검사")
    for name, val, ok in integ: p(f"  [{'통과' if ok else '확인 필요'}] {name}: {val}")
    p("")
    p(f"대표음 대조 (KANJIDIC2 korean_h · Unihan kHangul, 구자체 포함, 두음법칙 허용): 일치 {eum_ok:,} / {len(hun):,}")
    for x in eum_bad: p("  " + x)
    if any(x.startswith("枠") for x in eum_bad): p("  (枠는 일본에서 만든 한자라 한국 사전에 음이 없어요. 樺의 음을 빌려 쓰는 관례를 따랐어요)")
print(json.dumps({"words": len(uniq), "slots": slots, **cnt, "reading": dict(rd_cnt), "gaps": len(gaps),
                  "why": dict(why_cnt), "t_rev": len(t_rev), "integrity_fail": [n for n, _, ok in integ if not ok],
                  "eum_bad": len(eum_bad)}, ensure_ascii=False))
