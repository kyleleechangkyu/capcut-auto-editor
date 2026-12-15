# CapCut 자동 편집기

영상 하나를 넣으면 **컷 편집 + 자막**이 끝난 CapCut 초안이 만들어집니다.
완성본이 아니라 **초안**입니다 — CapCut에서 열어 손보고 내보내세요.

## 설치와 실행

맥과 Windows 모두 **데스크탑 앱**으로 받아서 바로 쓸 수 있습니다. 설치할 것이 없습니다
(ffmpeg·음성 인식 엔진이 앱 안에 들어 있음). 화면은 앱 자체 창에 뜹니다.

### 맥 (Apple Silicon)

1. `CapCut-AutoEditor-mac.zip` 을 받아 풀고, **`CapCut 자동편집기.app`** 을 응용 프로그램 폴더로 옮깁니다.
2. 처음 한 번은 "확인되지 않은 개발자" 경고가 뜹니다(서명하지 않은 앱).
   **시스템 설정 › 개인정보 보호 및 보안** 맨 아래의 **그래도 열기**를 누르면 그다음부터는 바로 열립니다.
3. 영상을 끌어다 놓거나 **파일 선택** → 끝나면 CapCut을 껐다 켜서 새 초안을 엽니다.

설정·결과·로그(`app.log`)는 `~/Library/Application Support/CapCut자동편집기` 에 저장됩니다.
예전 `.command` 방식을 쓰던 맥이면 처음 켤 때 그 폴더의 설정·패턴 학습 결과를 자동으로 이어받고,
형태소 분석기도 그 자리에 있는 것을 씁니다.

### Windows

1. `CapCut-AutoEditor-windows.zip` 을 받아 **압축을 풉니다**.
2. 폴더 안의 **`CapCutAutoEditor.exe`** 를 더블클릭 → 앱 창이 열립니다.
   "Windows의 PC 보호" 창이 뜨면 **추가 정보 → 실행** (서명되지 않은 앱이라 뜨는 안내).

설정·결과·로그는 `%LOCALAPPDATA%\CapCut자동편집기` 에 저장됩니다.

### 앱 받는 곳

[Releases](https://github.com/kyleleechangkyu/capcut-auto-editor/releases/latest)에 올라간 zip을 받습니다.
앱은 [Desktop build](.github/workflows/desktop-build.yml)가 GitHub의 맥·Windows 서버에서 만들고,
각 OS에서 실제로 편집(음성 인식 → 컷 → 자막 → CapCut 초안)과 앱 창 실행을 확인한 뒤 내보냅니다.

### 소스로 실행 (맥, 개발용)

준비물: **CapCut 데스크탑 앱**, **Homebrew**, **python3**.
**`CapCut 자동편집기.command` 를 더블클릭** → 브라우저에 화면이 열립니다.
처음 한 번은 ffmpeg·faster-whisper·pycapcut 설치가 돌아 몇 분 걸립니다.

### 공통

- 첫 편집 때 음성 인식 모델(약 1.6GB)을 한 번 내려받습니다.
- CapCut을 한 번 실행해 프로젝트를 하나 만들어 두어야 초안 폴더를 찾습니다. 초안 위치를
  바꿨다면 화면의 **세부 설정 › CapCut 초안 폴더**에 그 경로를 넣으세요.

### 선택: 자막 끊는 지점을 형태소 분석으로

`java` 와 KoreanAnalyzer(`KoreanAnalyzer-master/KoreanAnalyzer-0.2.2.3-jar-with-dependencies.jar`)를
앱 데이터 폴더(맥은 이 폴더, Windows는 `%LOCALAPPDATA%\CapCut자동편집기`)에 두면 자막을
문장·화제 단위로 더 자연스럽게 끊습니다. 용량(약 190MB) 때문에 넣지 않았고,
**없어도 앱은 글자 수 기준으로 정상 동작**합니다.

## 자막 스타일

CapCut의 텍스트 템플릿·말풍선·애니메이션은 코드로 만들 수 없어서,
**직접 고른 것을 그대로 복제**하는 방식을 씁니다.

1. CapCut에서 자막 한 줄을 원하는 스타일로 만들어 프로젝트를 저장합니다
2. 앱 화면의 **자막 스타일** 목록에서 그 프로젝트를 고릅니다
3. 무엇을 읽어냈는지 (말풍선·텍스트 효과·템플릿·애니메이션) 바로 아래에 표시됩니다

스타일을 바꾸고 싶으면 CapCut에서 그 프로젝트만 고치면 됩니다.
고르지 않으면 흰 글씨 + 검은 테두리의 기본 자막이 됩니다.

## 편집 결과 확인

편집이 끝나면 화면에 **타임라인 막대**가 나옵니다. 파란색이 남긴 부분,
회색·노랑·빨강이 각각 무음·말더듬·재촬영으로 잘라낸 부분입니다.
마우스를 올리면 구간과 사유가 보입니다.

컷이 과하거나 모자라면 **컷 세기**를 바꿔 다시 돌리세요.
같은 영상을 다시 돌릴 때는 음성 인식을 건너뛰어 몇 초면 끝납니다.

## 알아둘 것

- (맥) 넣은 영상은 `~/Movies/CapCut 자동편집기 미디어/` 에 보관됩니다 (CapCut이 macOS
  샌드박스로 실행돼 데스크탑·문서·다운로드 폴더의 파일은 읽지 못하기 때문입니다).
  **여기 파일을 옮기거나 지우면** CapCut에서 "미디어를 찾을 수 없음"이 뜹니다.
  (`파일 선택`으로 이미 이 폴더 안의 파일을 고르면 복사하지 않고, 바깥의 파일을
  고르면 이 폴더로 복사한 뒤 그 사본을 씁니다)
- 새 초안은 **CapCut을 껐다 켜야** 목록에 나타납니다.
- 결과 파일은 `work/<영상이름>/` 에 리포트(report.md), 자막(.srt), 원본 데이터(cuts.json)로 남습니다.

## 폴더 구조

```
CapCut 자동편집기.command   ← (맥) 이것만 더블클릭
desktop/launcher.py        데스크탑 앱 진입점 (서버 + 앱 창, pywebview)
desktop/mac.spec, desktop/windows.spec  맥 .app / Windows exe 빌드 설정 (PyInstaller)
agent/migrate.py           데스크탑 앱 첫 실행 때 예전 .command 폴더 설정 이어받기
tests/smoke_test.py        실행 중인 앱으로 편집을 끝까지 돌려보는 점검
app/server.py              로컬 앱 서버
app/ui.html                화면
agent/audio.py             ffmpeg — 오디오 추출, 영상 정보
agent/transcribe.py        음성 인식 (faster-whisper) + 캐시
agent/detect.py            컷 판정 + 타임라인 재계산
agent/subtitles.py         자막 줄 나누기 + SRT
agent/korean_break.py      형태소 분석으로 자막 끊는 지점 찾기 (없으면 자동으로 꺼짐)
agent/draft.py             CapCut 초안 쓰기 + 스타일 복제
agent/defaults.py          기본값
agent/paths.py             앱/데이터 폴더, ffmpeg 위치 (맥·Windows·exe 공통)
settings.json              화면에서 바꾼 설정 (자동 생성)
work/                      리포트·자막·중간 결과
```
