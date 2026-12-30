# U-뉴스 📰 — 내가 고른 뉴스만 모아 보는 맞춤 뉴스 앱

키워드·지역을 고르면 **구글 뉴스·다음 뉴스·연합뉴스·SBS·한겨레·매일경제** 공개 피드에서
원하는 기사만 모아 주는 광고 없는 뉴스 앱입니다. 같은 사건을 다룬 기사는 하나로 묶고,
요약·원문 링크·스크랩·메모·공유까지 한 화면에서 처리합니다.

| 구분 | 주소 |
|---|---|
| 🤖 **안드로이드 APK (v1.1.0)** | [UNews_v1.1.0.apk 내려받기](https://github.com/Kimtaeyoun0917/u-news/releases/download/v1.1.0/UNews_v1.1.0.apk) · [릴리스 페이지](https://github.com/Kimtaeyoun0917/u-news/releases/latest) |
| 📱 **아이폰 · PC 웹 (PWA)** | <https://kimtaeyoun0917.github.io/u-news/> — Safari에서 **공유 → 홈 화면에 추가** |
| 💻 **소스** | <https://github.com/Kimtaeyoun0917/u-news> |

> APK는 Android 8.0(API 26) 이상에서 동작합니다. 이전 버전 위에 덮어쓰기 설치가 되도록
> 서명 키는 릴리스마다 같아야 합니다(아래 "빌드" 참고).

---

## ✨ 기능

### 홈 — 뉴스
- **주요뉴스 캐러셀**: 맨 위에서 큰 사진과 헤드라인을 가로로 넘겨 봅니다(페이지 점 표시, 스와이프·마우스 끌기 지원).
  - **탭마다 맞는 주요뉴스**: 탭을 바꾸면 캐러셀 제목·기사가 그 탭에 맞게 바뀝니다(`전체 주요뉴스`, `대전 서구 주요뉴스`, `정치 주요뉴스`, `경제 주요뉴스` …). 사진이 있는 기사를 앞자리에 배치하고, 사진이 없거나 로드하지 못한 기사는 큰 빈 박스 대신 깔끔한 소스 배지·타이포그래피 카드로 보여줍니다.
- **카테고리**: `전체` · `키워드` · `지역뉴스` · `헤드라인` · `정치` · `경제` · `IT·과학` · `사회` · `스포츠`
  - **눌러서 드래그해 순서 변경**: 상단 카테고리 탭을 약 0.35초 **길게 누른 채 좌우로 끌면** 탭이 살짝 떠올라 흔들리며(다른 탭들이 비켜 주고) 놓는 즉시 순서가 저장됩니다. 짧게 탭하면 기존처럼 카테고리 전환, 바로 밀면 가로 스크롤.
  - **설정 → 카테고리 순서 · 표시 관리**: 각 행의 `≡` 손잡이를 위아래로 끌어 순서 변경, 스위치로 표시/숨김, ▲▼ 버튼, `기본 순서로 되돌리기`. `전체`는 항상 표시. 순서·표시는 저장되어 새로고침·재실행 후에도 유지됩니다(v1.0.0 사용자 데이터에 `정치`가 없으면 자동 삽입).
- **구독 키워드**: 여러 단어를 켜고 끄며 추가/삭제. 인기 추천 키워드 칩 제공.
- **지역뉴스**: 전국 17개 시·도와 주요 시·군·구(대전 5개 구, 서울 주요 구, 경기 주요 시 등)를 **다중 선택**하면
  지역별 뉴스 쿼리를 자동으로 만들어 모읍니다. (예: `대전 서구`, `대전 유성구`)
- **비슷한 뉴스 묶기**: 제목을 한글 2-gram으로 비교(자카드 유사도)해 같은 사건 기사를 하나의 카드로 묶고
  `비슷한 기사 N건` 배지를 답니다. 카드를 열면 묶인 기사 목록(언론사별 제목·링크)이 보입니다.
- **카드**: 썸네일 사진 · 제목 · 한줄 요약 · 언론사/소스 배지 · 상대 시각(`12분 전`) · 읽음 표시 · 빠른 스크랩·공유.

### 기사 상세
- 대표 사진, 제목, 언론사·소스·발행 시각
- **요약**: RSS 설명을 정리해 보여 주고, 요약이 없는 기사(구글 뉴스 등)는
  원문 페이지의 `og:description`을 가져와 보충합니다. (가져오지 못하면 그 사실을 솔직히 표시)
- **비슷한 기사 목록**에서 각 언론사 원문으로 바로 이동
- **원문 열기** · **공유**(제목 + 요약 + 링크) · **스크랩** · **메모(코멘트)** 작성·수정·삭제

### 검색
- 상단 검색창으로 **현재 불러온 피드·스크랩 안에서 즉시 필터**
- **새 키워드 뉴스 검색**: 원하는 단어로 구글 뉴스·다음 뉴스를 바로 조회하고
  `구독 키워드로 추가` 버튼으로 바로 구독

### 스크랩
- 저장한 기사 모아보기, 스크랩·메모 안에서 검색, 메모 수정, 공유, 원문 열기, 삭제

### 설정 (모든 기능 ON/OFF)
| 항목 | 설명 |
|---|---|
| 뉴스 소스 ON/OFF | 구글 뉴스 · 다음 뉴스 · 연합뉴스 · SBS · 한겨레 · 매일경제 |
| 검색 주기 | 수동만 / 30분 / 1시간 / 3시간 / 6시간 / 12시간 (`JobScheduler` 주기 작업 + 앱을 열 때 확인) |
| 새 기사 알림 | Android 13+ 알림 권한 요청, 테스트 알림, 백그라운드 새 기사 알림 |
| 방해 금지 시간 | 밤 10시 ~ 아침 7시 알림 끄기 |
| 비슷한 뉴스 묶어보기 | 중복 기사 묶기 ON/OFF |
| 썸네일 사진 표시 | 끄면 사진 없이 텍스트 위주(히어로도 텍스트 슬라이드) |
| Wi-Fi에서만 자동 새로고침 | 데이터 절약 |
| 읽은 기사 흐리게 표시 | |
| 다크 모드 / 큰 글씨 모드 | |
| 제외어(뮤트 키워드) 필터 | 제외어 추가·삭제, 켜면 제목·요약에 그 단어가 든 기사 숨김 |
| 백업 · 복원 | 스크랩·설정·키워드·지역을 JSON으로 내보내기(공유) / 불러오기 |
| 앱 공유하기 | Android APK 링크 + 아이폰 웹 링크를 공유 시트로 |
| 업데이트 확인 | GitHub 최신 릴리스 조회 → 새 버전이면 변경사항 안내 → APK 다운로드(진행률) → 설치 화면 |
| 앱 시작 시 업데이트 확인 (기본 ON) | 앱을 열 때 백그라운드로 최신 릴리스를 확인해, 새 버전이 있으면 **홈 맨 위 배너**(`새 버전 vX.X.X가 나왔어요! [업데이트] [나중에]`)로 알려줍니다. [업데이트] → 변경사항 → 다운로드 진행률 → 설치 화면. 웹/아이폰(PWA)은 새 서비스 워커가 준비되면 `새 버전이 있어요 · [업데이트]` 배너를 띄우고 누르면 즉시 최신 화면으로 바뀝니다. |

---

## 📡 뉴스 소스 — 실제로 확인한 것

모두 **API 키·로그인 없이** 기기에서 공개 피드를 직접 읽는 방식입니다. (실측 2026-12-31 기준)

| 소스 | 방식 | 확인 결과 |
|---|---|---|
| **구글 뉴스** | RSS `news.google.com/rss` (검색·주제별 헤드라인) | ✅ 안정적. 키워드·지역 검색, 경제/IT·과학/사회/스포츠/**정치**(`topic=POLITICS`) 주제 피드. RSS에 썸네일·요약이 없어 원문에서 보충 |
| **다음 뉴스** | HTML — `news.daum.net` 헤드라인, `news.daum.net/politics` **정치**, `m.search.daum.net` 키워드 검색(최신순) | ✅ 동작. 썸네일·요약·언론사·시각 파싱(검색 결과 링크가 `cp.news.search.daum.net/p/…` 형식으로 바뀐 것 반영). 지운·키워드 탭에서 구글 뉴스보다 우선 병합 |
| **연합뉴스** | RSS `yna.co.kr/rss/{news,politics,economy,industry,society,international,sports,culture,health}.xml` | ✅ 동작. 요약·`media:content` 썸네일 포함 |
| **SBS** | RSS `news.sbs.co.kr/news/SectionRssFeed.do?sectionId=01/02/03/07/08/09` (정치·경제·사회·국제·문화·스포츠) | ✅ 동작. 요약·썸네일 포함 |
| **한겨레** | RSS `hani.co.kr/rss/`, `politics/`, `economy/`, `society/`, `sports/`, `science/` | ✅ 동작. 설명 안의 이미지에서 썸네일 추출 |
| **매일경제** | RSS `mk.co.kr/rss/30000001/` (헤드라인) | ✅ 동작. 요약·썸네일 포함 |

**빼거나 대체한 소스** (정직한 기록)
- MBC RSS(`imnews.imbc.com`)는 XML 대신 HTML 오류 페이지를 돌려줬고, KBS RSS는 빈 응답이었습니다.
- JTBC RSS(`fs.jtbc.co.kr`)는 2024년 기사에서 멈춰 있어 최신 뉴스 소스로 쓰지 않았습니다.
- 한국경제 RSS는 403, 네이트 뉴스 RSS는 응답 시간 초과였습니다.
- 네이버 뉴스 RSS(`news.naver.com/main/rss/`)는 404(서비스 종료)입니다.
- 구글 뉴스 링크(`news.google.com/rss/articles/...`)는 브라우저에서 열면 원문으로 넘어갑니다.
  앱은 원문 요약·사진을 가져올 때 이 중간 페이지에서 `data-n-au`(실제 원문 주소)와 `og:` 메타를 읽습니다.

### 웹(아이폰) 모드의 CORS 안내
브라우저는 다른 사이트의 RSS·HTML을 CORS 때문에 직접 읽을 수 없습니다. 그래서 안드로이드 앱은
기기에서 직접(HttpURLConnection) 받지만, **웹/아이폰 모드**에서는 공개 프록시를 거칩니다.

1. **rss2json** (`api.rss2json.com`) — RSS → JSON. 가장 빠름(무료 사용 한도 있음, 429가 나면 잠시 뒤 재시도, 계속 막히면 90초 동안 건너뜀)
2. **r.jina.ai** — 웹페이지·RSS를 마크다운으로 읽음. 다음 뉴스 검색/헤드라인, 그리고 rss2json 이 막힐 때의 대체 경로
3. **allorigins** (`api.allorigins.win`) — 마지막 대체(raw)

- **웹/아이폰 모드 사진 보충**: 구글 뉴스·다음 검색 등 RSS에 사진이 없는 기사는 `r.jina.ai`로 원문 마크다운을 읽어 `![...](https://…)` 이미지 중 기사 날짜·크기·경로를 따져 대표 사진을 골라 채웁니다(원문 URL의 `og:image`와 allorigins HTML도 대체 경로로 시도). 사진을 찾지 못하거나 로드에 실패하면 큰 빈 박스 대신 소스 배지 플레이스홀더/타이포그래피 카드로 보입니다.
- 모든 `<img>`에 `referrerpolicy="no-referrer"`가 붙어 `daumcdn.net`·`imgnews.pstatic.net` 등 외부 이미지 핫링크 차단을 피합니다.
- 무료 공개 프록시라 사용량이 잠시 막히면 "불러오지 못했어요. 잠시 뒤 다시 시도해 주세요." 안내가 나옵니다.
- 아이폰에서는 Safari **공유 → 홈 화면에 추가** 후 설정 탭의 안내를 따라 주세요.

---

## 🔒 개인정보

- **계정 없음 · 로그인 없음 · 서버 없음 · 광고 없음 · 분석 도구 없음.**
- 설정·키워드·지역·스크랩·메모·읽음 기록은 **이 기기 안에만** 저장됩니다.
  - Android: `SharedPreferences` (`unews_prefs`)
  - 웹/아이폰: `localStorage`
- 네트워크 요청은 뉴스 사이트의 공개 피드, 원문 페이지(요약 보충), GitHub 릴리스 API, 그리고 웹 모드의 공개 프록시로만 나갑니다.
- 앱 권한: `INTERNET`, `ACCESS_NETWORK_STATE`, `POST_NOTIFICATIONS`(Android 13+), `RECEIVE_BOOT_COMPLETED`(주기 작업 재예약),
  `REQUEST_INSTALL_PACKAGES`(앱 내 업데이트 설치). 그 외 권한은 요청하지 않습니다.

---

## 🛠 빌드 (Gradle 없이, JDK 17 + Android build-tools 34)

웹 UI는 `docs/index.html` **한 파일**을 고쳐 쓰고(깃허브 페이지와 같은 파일), APK를 빌드할 때
`android/app/src/main/assets/index.html`로 복사해 넣습니다.

```bash
export JAVA_HOME=/path/to/jdk-17
export BUILD_TOOLS=/path/to/android/build-tools/34.0.0
export ANDROID_JAR=/path/to/platforms/android-34/android.jar
export KEYSTORE=/path/to/u-news.keystore     # 다음 버전 덮어쓰기 설치에 같은 키가 꼭 필요
export KS_ALIAS=unews
export KS_PASS='...'
export VERSION_CODE=2
export VERSION_NAME=1.1.0

bash android/tools/build-apk.sh ./UNews_v1.1.0.apk
```

- 패키지 `com.kimtaeyoun.unews` · `minSdk 26` · `targetSdk 34` · 순수 Java + WebView(AndroidX 없음)
- 아이콘: `python3 tools/make_icons.py`
- 자동 테스트(Playwright, 390×844): `python3 tests/test_ui.py`
  - 자동 확인 110개: 네이티브 모드(브리지 모의 + 로컬 `/proxy`로 실제 뉴스) 88개(정치 탭·상단 탭 길게 눌러 드래그·카테고리 관리 화면·자동 업데이트 배너 포함) + 웹 모드 라이브 19개(지역뉴스·정치·경제 탭 전환 시 주요뉴스 제목 교체와 캐러셀·카드 실제 이미지 로드 포함) + rss2json 막혔을 때 r.jina.ai 대체 경로 1개

### 프로젝트 구조
```
docs/                      GitHub Pages (PWA: 아이폰·PC 웹)
  index.html               앱 UI 전체(HTML+CSS+JS 한 파일)
  manifest.webmanifest · sw.js · icon-192/512.png · apple-touch-icon.png
  release-notes-1.0.0.md · release-notes-1.1.0.md
android/
  app/src/main/AndroidManifest.xml
  app/src/main/java/com/kimtaeyoun/unews/
    MainActivity.java        WebView 띄우기, 권한, 뒤로가기, 백업 파일 선택
    UNewsNative.java         JS 브리지: 가져오기·상태 저장·공유·알림·예약·업데이트 다운로드·백업
    UNewsFeed.java           백그라운드용 HTTP + 구글 뉴스 RSS 파서
    UNewsJobService.java     주기 작업: 새 기사 확인·알림
    UNewsScheduler.java      검색 주기 → JobScheduler.setPeriodic
    UNewsNotify.java         알림 채널·알림
    BootReceiver.java        재부팅 후 예약 복구
    UNewsFileProvider.java   다운로드 APK·백업 파일을 다른 앱에 넘기는 ContentProvider
  app/src/main/res/          아이콘·알림 아이콘·앱 이름
  tools/build-apk.sh
tests/test_ui.py
tools/make_icons.py
```

---

## 🔄 앱 내 업데이트 · 공유

- **업데이트 확인**(설정 → 앱 → 업데이트 확인): `https://api.github.com/repos/Kimtaeyoun0917/u-news/releases/latest` 를 조회해
  `tag_name`(예: `v1.0.1`)이 현재 버전보다 높으면 변경사항과 `다운로드 및 설치` 버튼을 보여 줍니다.
  - 내려받기: `UNewsFileProvider`(content://) 로 설치 화면을 띄웁니다. `알 수 없는 앱 설치` 권한이 없으면 설정 화면으로 안내하고,
    권한 허용 뒤 "설치 계속"을 누르면 바로 이어집니다. 문제가 있으면 `릴리스 페이지 열기` 로 대체합니다.
  - 웹(PWA)은 열 때마다 최신 버전이 자동 적용됩니다(서비스 워커 캐시 이름으로 버전 관리).
- **앱 공유하기**: Android Share Sheet로 APK 다운로드 주소·아이폰 웹 주소·저장소 주소를 함께 보냅니다.
  웹에서는 `navigator.share`, 없으면 클립보드 복사로 대체합니다.

### 새 버전 내는 법
1. `docs/index.html` 의 `APP_VERSION`(웹 배너·캐시 이름)을 올리고 `APK_URL` 도 새 릴리스로 바꾸고, `sw.js` 의 `CACHE` 도 올립니다.
2. 빌드할 때 `VERSION_CODE`(정수 증가) · `VERSION_NAME`(예: 1.1.0)을 바꿔 APK를 만듭니다.
3. GitHub Release `v1.1.0` 에 `UNews_v1.1.0.apk` 를 올리면 앱의 "업데이트 확인"과 **앱 시작 시 자동 업데이트 배너**가 자동으로 찾아냅니다.
4. 웹(PWA)은 `sw.js` 내용이 바뀌면 새 서비스 워커가 waiting 상태로 기다렸다가 앱 상단 `새 버전이 있어요 · [업데이트]` 배너를 띄웁니다(누르면 `SKIP_WAITING` 후 자동 새로고침).

---

## ⚠️ 확인하지 못한 것
- **실제 안드로이드 기기 설치·동작**은 이 저장소를 만든 환경에서 기기를 다룰 수 없어 검증하지 못했습니다.
  (정적 검증: 서명 v2/v3, `aapt2 dump badging` 패키지·버전·SDK·권한, assets/index.html 일치)
- 백그라운드 `JobScheduler` 주기 작업과 알림은 코드로 구현했지만 실제 기기에서의 실행(특히 제조사 배터리 최적화)은 미검증입니다.
- 앱 내 자가 업데이트의 끝까지(다운로드 → 설치 권한 → 설치)는 v1.0.1 릴리스가 생겨야 실기기에서 확인할 수 있습니다.
  현재는 가짜 릴리스 응답으로 흐름만 자동 테스트했습니다.
- 웹/아이폰 모드는 실제 아이폰 Safari가 아닌 Chromium(390×844)으로 확인했습니다.

## 라이선스
MIT — `LICENSE` 참고. 뉴스 기사의 저작권은 각 언론사에 있으며, U-뉴스는 공개 피드의 제목·요약을 보여 주고 원문 링크로 연결합니다.
