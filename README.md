# 나의 한자 사전

일본 상용한자 2,136자를 한국 훈음(日 → 날 일)으로 찾아보고, 일본 획순을 보고 따라 쓰는 휴대폰용 웹앱(PWA)이에요. 홈 화면에 설치하면 앱처럼 열리고, 인터넷 없이도 돼요.

- 검색: 한자 · 훈음(날 일) · 일본어 읽기(にち) · 영어
- 읽기와 단어: 음독·훈독마다 자주 쓰는 단어와 한국어 뜻, 누르면 발음
- 획순 보기 · 따라 쓰기 (별 1~3개)
- 오늘의 문제 7문제 (고르기 5 + 백지 쓰기 2), 오답 노트, 진도 막대, 연속 학습일
- 학습 기록 파일로 내보내기·불러오기(합치기)

## 폴더

| 폴더·파일 | 내용 |
|---|---|
| [`app/`](app/) | 앱 자체 (이 폴더가 GitHub Pages로 올라가요). 자세한 설명은 [app/README.md](app/README.md) |
| [`kanji-data/`](kanji-data/) | 앱 데이터를 만드는 원본 표와 스크립트. 자세한 설명은 [kanji-data/README.md](kanji-data/README.md) |
| `hanja-stroke-practice.html` | 처음 만든 상용한자 10자 획순·따라 쓰기 연습 페이지 (파일 하나로 열려요) |
| `.github/workflows/pages.yml` | `main`에 올릴 때마다 `app/`을 GitHub Pages로 내보내는 설정 |

## GitHub Pages로 휴대폰에 설치하기

PWA 설치와 오프라인 기능은 https 주소에서만 돼요.

1. GitHub에 **공개(Public)** 저장소를 만들어요 (예: `nihongo-kanji`). 무료 계정에서는 공개 저장소만 Pages를 쓸 수 있어요.
2. 저장소 **Settings → Pages → Build and deployment → Source**를 **GitHub Actions**로 골라요.
3. 이 폴더를 올려요 (`git push`). 올릴 때마다 **Actions** 탭에서 배포가 1~2분 돌아요.
4. `https://<GitHub 아이디>.github.io/nihongo-kanji/` 주소를 휴대폰에서 열고 설치해요.
   - 아이폰: Safari → 공유 버튼 → "홈 화면에 추가"
   - 안드로이드: Chrome → "설치" 버튼, 또는 메뉴(⋮) → "앱 설치"

## 고친 뒤 다시 올리기

1. 데이터나 앱 파일을 고쳐요.
2. `python kanji-data/tools/build_app_data.py kanji-data app/data` 를 돌려요 (`app/sw.js`의 `VERSION`이 자동으로 바뀌어서, 휴대폰이 새 파일을 받아요).
3. 커밋하고 `git push` 하면 끝이에요.

## 라이선스

- **한자·단어·획순 데이터** (`kanji-data/`, `app/data/`): 아래 자료를 합쳐 고친 것이라, 직접 넣은 한국어 뜻까지 포함해 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/deed.ko)으로 나눠요. 다시 쓰거나 고쳐서 나눌 때는 출처를 밝히고 같은 조건으로 나눠 주세요. 원자료 라이선스 전문과 고지는 [`kanji-data/LICENSE.txt`](kanji-data/LICENSE.txt)에 있어요.
  - 획순: [KanjiVG](https://kanjivg.tagaini.net) © Ulrich Apel, CC BY-SA 3.0
  - 한자 정보·예시 단어: [KANJIDIC2](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project) · [JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project) © EDRDG, CC BY-SA 4.0
  - 단어 후리가나: [JmdictFurigana](https://github.com/Doublevil/JmdictFurigana), CC BY-SA
  - 한국 훈음: [libhangul](https://github.com/libhangul/libhangul) hanja.txt © Choe Hwanjin, BSD
  - 이체자 연결: [Unihan](https://www.unicode.org/charts/unihan.html) © Unicode, Inc., Unicode License v3
- **앱 코드** (`app/*.js`, `*.html`, `*.css`, `kanji-data/tools/`): 아직 라이선스를 정하지 않았어요.
