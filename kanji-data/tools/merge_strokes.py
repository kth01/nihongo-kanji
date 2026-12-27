"""KanjiVG 획 데이터를 상용한자 데이터(joyo_hunum.json)에 연결한다.
usage: python -I merge_strokes.py <kanjivg kanji 폴더> <kanji-data 폴더>

출력
  joyo_strokes.json : {한자: {"strokes":[path d...], "types":[획 종류...], "nums":[[x,y]...], "parts":[부품...]}}
                      좌표계는 KanjiVG 그대로 109x109 (획 중심선, stroke-width 3 정도로 그림)
  joyo_hunum.json / joyo_hunum.csv 에 kvg_file, kvg_strokes, stroke_check 칸 추가
"""
import csv, json, os, re, sys
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
KVG, OUT = sys.argv[1], sys.argv[2]
NS = {"svg": "http://www.w3.org/2000/svg"}
KVG_NS = "{https://kanjivg.tagaini.net/}"   # 최근 배포본의 네임스페이스
KVG_NS_OLD = "{http://kanjivg.tagaini.net}"

def kattr(el, name):
    return el.get(KVG_NS + name) or el.get(KVG_NS_OLD + name)

def load(ch):
    fname = f"{ord(ch):05x}.svg"
    path = os.path.join(KVG, fname)
    if not os.path.exists(path):
        return None, fname
    root = ET.parse(path).getroot()
    paths = []
    for p in root.iter("{http://www.w3.org/2000/svg}path"):
        m = re.search(r"-s(\d+)$", p.get("id", ""))
        if m:
            paths.append((int(m.group(1)), p.get("d"), kattr(p, "type") or ""))
    paths.sort()
    nums = []
    for g in root.iter("{http://www.w3.org/2000/svg}g"):
        if g.get("id", "").startswith("kvg:StrokeNumbers"):
            for t in g.iter("{http://www.w3.org/2000/svg}text"):
                m = re.search(r"matrix\(1 0 0 1 ([\d.\-]+) ([\d.\-]+)\)", t.get("transform", ""))
                nums.append((int(t.text), [float(m.group(1)), float(m.group(2))]))
    nums.sort()
    # 부품: 글자 그룹 바로 아래 그룹들의 element
    parts = []
    main = next((g for g in root.iter("{http://www.w3.org/2000/svg}g")
                 if g.get("id") == f"kvg:{ord(ch):05x}"), None)
    if main is not None:
        for g in main.findall("{http://www.w3.org/2000/svg}g"):
            e = kattr(g, "element")
            if e and e not in parts:
                parts.append(e)
    return dict(strokes=[d for _, d, _ in paths], types=[t for _, _, t in paths],
                nums=[xy for _, xy in nums], parts=parts), fname

rows = json.load(open(os.path.join(OUT, "joyo_hunum.json"), encoding="utf-8"))

# KanjiVG 에 그 글자가 없을 때 대신 쓸 글자 (상용한자표 글자 → KanjiVG 에 있는 같은 글자)
FALLBACK = {"𠮟": "叱"}

strokes, problems = {}, []
for r in rows:
    c = r["kanji"]
    data, fname = load(c)
    used = c
    if data is None and c in FALLBACK:
        used = FALLBACK[c]
        data, fname = load(used)
    if data is None:
        r.update(kvg_file=None, kvg_strokes=None, stroke_check="KanjiVG 없음")
        problems.append((c, "KanjiVG 없음"))
        continue
    n = len(data["strokes"])
    if n == r["strokes"]:
        check = "일치"
    elif n in r.get("strokes_all", []):
        # 2010년 추가 상용한자 등: 상용한자표 자형 기준 획수가 KANJIDIC 의 다른 값과 같음
        check = f"일치 (상용한자표 자형 {n}획, KANJIDIC 대표값 {r['strokes']}획)"
    else:
        check = f"다름 (KANJIDIC {r['strokes']}획)"
    if used != c:
        check += f" · {used} 파일 사용"
    if len(data["nums"]) != n:
        check += " · 획 번호 위치 수 다름"
    r.update(kvg_file=fname, kvg_strokes=n, stroke_check=check)
    if not check.startswith("일치"):
        problems.append((c, check))
    strokes[c] = data

with open(os.path.join(OUT, "joyo_strokes.json"), "w", encoding="utf-8") as f:
    json.dump(strokes, f, ensure_ascii=False, separators=(",", ":"))
with open(os.path.join(OUT, "joyo_hunum.json"), "w", encoding="utf-8") as f:
    json.dump(rows, f, ensure_ascii=False, indent=1)

# CSV 에 칸 추가 (기존 CSV 를 읽어서 뒤에 붙임)
csv_path = os.path.join(OUT, "joyo_hunum.csv")
with open(csv_path, encoding="utf-8-sig", newline="") as f:
    table = list(csv.reader(f))
head = table[0]
for col in ("KanjiVG 파일", "KanjiVG 획수", "획수 대조"):
    if col in head:
        i = head.index(col)
        for row in table: del row[i:i + 1]
        head = table[0]
head += ["KanjiVG 파일", "KanjiVG 획수", "획수 대조"]
by = {r["kanji"]: r for r in rows}
for row in table[1:]:
    r = by[row[0]]
    row += [r["kvg_file"] or "", r["kvg_strokes"] or "", r["stroke_check"]]
with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
    csv.writer(f).writerows(table)

stats_path = os.path.join(OUT, "stats.json")
stats = json.load(open(stats_path, encoding="utf-8"))
stats["kanjivg"] = dict(linked=len(strokes), total=len(rows),
                        match=sum(1 for r in rows if r["stroke_check"].startswith("일치")),
                        joyo_form=[r["kanji"] for r in rows if r["stroke_check"].startswith("일치 (")],
                        problems={c: p for c, p in problems})
with open(stats_path, "w", encoding="utf-8") as f:
    json.dump(stats, f, ensure_ascii=False, indent=1)

size = os.path.getsize(os.path.join(OUT, "joyo_strokes.json"))
print(f"linked {len(strokes)}/{len(rows)}, strokes.json {size/1024:.0f} KB")
for c, p in problems:
    print(" ", c, p)
