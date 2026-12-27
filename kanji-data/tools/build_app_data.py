"""kanji-data 를 앱에서 쓰기 좋은 작은 파일로 만든다.
usage: python -I build_app_data.py <kanji-data 폴더> <app/data 폴더>

kanji.json   : 검색·상세 화면용 (한 글자 = 짧은 키를 가진 객체 1개)
strokes.json : 획순 (joyo_strokes.json 에서 strokes, nums, parts 만)
words.json   : 읽기별 예시 단어 (joyo_words.json 을 줄인 것)
"""
import json, os, sys

SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
rows = json.load(open(os.path.join(SRC, "joyo_hunum.json"), encoding="utf-8"))
strokes = json.load(open(os.path.join(SRC, "joyo_strokes.json"), encoding="utf-8"))

kanji = []
for r in rows:
    k = r["kanji"]
    item = {
        "k": k,
        "h": r["hunum"],                       # 대표훈음
        "ko": r["ko_eum"],                     # 한국음 전부
        "on": r["on"],                         # 음독 (가타카나)
        "kun": r["kun"],                       # 훈독 (히라가나, . 뒤는 오쿠리가나)
        "en": r["en"][:5],
        "g": r["grade"],                       # 1~6, 8 = 중학 이상
        "s": len(strokes[k]["strokes"]),       # 획수 (KanjiVG = 상용한자표 자형)
        "f": r["freq"],
    }
    if r.get("note"): item["n"] = r["note"]
    if len(r["all_hunum"]) > 1: item["all"] = r["all_hunum"]
    if r["status"] == "제안": item["p"] = 1   # 자료에 없어 제안한 훈음
    kanji.append(item)

with open(os.path.join(OUT, "kanji.json"), "w", encoding="utf-8") as f:
    json.dump(kanji, f, ensure_ascii=False, separators=(",", ":"))
slim = {k: {"d": v["strokes"], "n": v["nums"], "p": v["parts"]} for k, v in strokes.items()}
with open(os.path.join(OUT, "strokes.json"), "w", encoding="utf-8") as f:
    json.dump(slim, f, ensure_ascii=False, separators=(",", ":"))
# 읽기별 예시 단어: {한자: [[읽기, "o"|"k", [[후리가나 붙은 단어, 한국어, 영어], ...]], ...]}
# 후리가나 형식: [街|がい][路|ろ][樹|じゅ] / [明|あか]るい / お[茶|ちゃ]
wpath = os.path.join(SRC, "joyo_words.json")
if os.path.exists(wpath):
    words = json.load(open(wpath, encoding="utf-8"))
    slim_w = {}
    for k, groups in words.items():
        out = []
        for g in groups:
            ws = []
            for w in g["w"]:
                ruby = "".join(f"[{t}|{r}]" if r else t for t, r in w["s"])
                en = "; ".join(w["en"].split("; ")[:2])
                ws.append([ruby, w.get("ko", ""), "" if w.get("ko") else en])
            out.append([g["r"], "o" if g["t"] == "on" else "k", ws])
        slim_w[k] = out
    with open(os.path.join(OUT, "words.json"), "w", encoding="utf-8") as f:
        json.dump(slim_w, f, ensure_ascii=False, separators=(",", ":"))

# 데이터 라이선스 파일도 앱 폴더에 같이 둬요 (배포되는 데이터 옆에 출처·조건이 있어야 해요)
lic = os.path.join(SRC, "LICENSE.txt")
if os.path.exists(lic):
    open(os.path.join(OUT, "LICENSE.txt"), "w", encoding="utf-8", newline="\n").write(open(lic, encoding="utf-8").read())

for name in ("kanji.json", "strokes.json", "words.json"):
    print(name, round(os.path.getsize(os.path.join(OUT, name)) / 1024), "KB")

# sw.js 의 VERSION 을 앱 파일 내용의 해시로 바꿔요.
# 파일이 바뀌면 VERSION 이 바뀌고, 휴대폰의 앱이 옛 캐시를 버리고 새 파일을 받아요.
import hashlib, re
APP = os.path.dirname(os.path.abspath(OUT))
sw_path = os.path.join(APP, "sw.js")
if os.path.exists(sw_path):
    sw = open(sw_path, encoding="utf-8").read()
    assets = re.search(r"const ASSETS = \[(.*?)\];", sw, re.S).group(1)
    h = hashlib.sha1()
    for f in re.findall(r"'([^']+)'", assets):
        p = os.path.join(APP, f)
        if os.path.isfile(p):
            h.update(f.encode()); h.update(open(p, "rb").read())
    ver = "v-" + h.hexdigest()[:10]
    new = re.sub(r"const VERSION = '[^']*';", f"const VERSION = '{ver}';", sw, count=1)
    if new != sw:
        open(sw_path, "w", encoding="utf-8", newline="\n").write(new)
    print("sw.js VERSION", ver)
