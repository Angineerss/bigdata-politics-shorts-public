"""조원별 받아쓰기 키트(zip)를 만든다. split_assignments.py 다음에 실행.

실행: python -I scripts/make_kits.py   (팀프로젝트 폴더에서)
출력: data/assign/kit_awon.zip, kit_yuri.zip (원석은 이 컴퓨터에서 직접 실행)
키트 내용: setup.bat, run.bat, transcribe_shorts.py, assign_<이름>.csv, README.txt
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSIGN = ROOT / "data" / "assign"
KIT_MEMBERS = {"awon": "최아원", "yuri": "팜 응우옌(유리)"}

# 원석 컴퓨터의 가상환경과 똑같은 버전 (결과를 하나의 자료로 합치려면 모델·라이브러리 버전이 같아야 함)
PACKAGES = ("faster-whisper==1.2.1 yt-dlp==2026.11.23 av==15.1.0 ctranslate2==4.9.1 "
            "pandas==3.1.1 onnxruntime==1.32.0 tokenizers==0.23.3 huggingface-hub==2.4.0")

SETUP_BAT = r"""@echo off
rem Setup for shorts transcription (run once). Safe to run again.
setlocal
cd /d "%~dp0"
set VENV=%USERPROFILE%\.venvs\shorts-whisper

echo [1/3] Checking Python 3.12 ...
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.12 not found. Installing with winget ...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo.
  echo ============================================================
  echo  Python 3.12 installed. CLOSE this window and run setup.bat AGAIN.
  echo  If winget failed, see README section [Python install].
  echo ============================================================
  pause
  exit /b 1
)
py -3.12 --version

echo [2/3] Creating virtual environment: %VENV%
if not exist "%VENV%\Scripts\python.exe" py -3.12 -m venv "%VENV%"
if errorlevel 1 goto fail

echo [3/3] Installing packages (takes a few minutes) ...
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install {packages}
if errorlevel 1 goto fail

"%VENV%\Scripts\python.exe" -c "import faster_whisper, yt_dlp, pandas; print('OK: setup finished')"
if errorlevel 1 goto fail
echo.
echo ============================================================
echo  Setup finished. Now run run.bat
echo ============================================================
pause
exit /b 0

:fail
echo.
echo ************ SETUP FAILED. Send a screenshot of this window to the team chat. ************
pause
exit /b 1
"""

RUN_BAT = r"""@echo off
rem Transcribe assigned shorts. Stop anytime (close window or Ctrl+C); run again to resume.
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set VENV=%USERPROFILE%\.venvs\shorts-whisper
if not exist "%VENV%\Scripts\python.exe" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
"%VENV%\Scripts\python.exe" -I transcribe_shorts.py --input assign_{member}.csv --out transcripts_{member}.csv --audio-dir "%USERPROFILE%\shorts_audio"
echo.
echo ============================================================
echo  Stopped or finished. If the last line shows the total seconds, you are done.
echo  Otherwise just run run.bat again (it resumes).
echo ============================================================
pause
"""

README = """받아쓰기 분담 안내서 ({name}님용)
==================================================

(같은 내용의 구글 문서: 드라이브 02_데이터 전처리 > 받아쓰기 작업 안내서)

이 키트는 담당 숏츠 {n}개(오디오 약 {hours:.0f}시간)의 음성을 글자로 옮깁니다.
yt-dlp가 숏츠의 소리만 내려받고, Whisper(AI 음성인식)가 내 컴퓨터에서 받아씁니다.
결과는 이 폴더의 transcripts_{member}.csv 한 파일에 쌓입니다.

■ 예상 시간
  - 컴퓨터 성능에 따라 약 {lo:.0f}~{hi:.0f}시간 (영상 1분당 20~30초)
  - 한 번에 다 할 필요 없습니다. 언제든 창을 닫아 멈추고, run.bat을 다시 실행하면
    끝난 영상은 건너뛰고 이어서 합니다. 밤새 켜 두는 것을 추천합니다.
  - 중요한 영상(선거 주변 구간)부터 처리하도록 순서가 정해져 있습니다.

■ 준비물
  - Windows 노트북, 인터넷, 여유 공간 약 3GB (AI 모델 1.6GB + 프로그램)
  - 충전기 연결 (배터리로 돌리면 느리고 꺼질 수 있음)

--------------------------------------------------
1단계. 압축 풀기
--------------------------------------------------
  zip 파일을 C:\\shorts_kit 처럼 경로가 짧고 영어로 된 폴더에 풉니다.
  (바탕화면이나 OneDrive 폴더도 되지만, 문제가 생기면 C:\\shorts_kit 으로 옮겨 주세요)

  풀고 나면 폴더 안에 이 파일들이 있어야 합니다.
    setup.bat / run.bat / transcribe_shorts.py / assign_{member}.csv / README.txt

--------------------------------------------------
2단계. 설치 (처음 한 번만)
--------------------------------------------------
  setup.bat 을 더블클릭합니다.
  - "Windows의 PC 보호" 파란 창이 뜨면: [추가 정보] → [실행]
  - Python 3.12가 없으면 자동 설치를 시도합니다. 설치가 끝났다는 메시지가 나오면
    창을 닫고 setup.bat 을 한 번 더 실행합니다.
  - 마지막에 "OK: setup finished" 가 보이면 성공입니다.

  [Python install] 자동 설치가 실패하면
    https://www.python.org/downloads/release/python-3120/ 아래쪽
    "Windows installer (64-bit)"를 받아 설치합니다.
    설치 첫 화면에서 "Add python.exe to PATH"에 체크하고 Install Now.
    그다음 setup.bat 을 다시 실행합니다.
    ※ 이미 Python 3.13 이상만 깔려 있어도 3.12를 따로 설치해야 합니다 (같이 깔려도 괜찮음).

--------------------------------------------------
3단계. 실행
--------------------------------------------------
  run.bat 을 더블클릭합니다.
  - 처음 실행하면 AI 모델(약 1.6GB)을 내려받느라 몇 분간 멈춘 것처럼 보일 수 있습니다.
  - 정상이면 이런 줄이 계속 올라옵니다.
      [12/{n}] 더불어민주당 AbCdEf12345 ok 21.3s/58s | 안녕하십니까 ...
    → 12번째 영상, 58초짜리를 21.3초 만에 받아씀
  - 맨 마지막에 "완료: 총 ...초" 가 나오면 담당분이 모두 끝난 것입니다.

  실행 중에는
  - 노트북 덮개를 닫거나 절전 모드로 들어가면 멈춥니다.
    설정 → 시스템 → 전원 → "화면 및 절전"에서 전원 연결 시 절전을 "안 함"으로 바꿔 두세요.
  - 다른 작업(인터넷, 문서)은 해도 되지만 컴퓨터가 느려질 수 있습니다.

--------------------------------------------------
4단계. 결과 올리기
--------------------------------------------------
  폴더 안의 transcripts_{member}.csv 를 구글 드라이브
  [빅데이터와 정치 8조 팀플 > 02_데이터 전처리 > transcripts] 폴더에 올립니다.
  - 다 끝나지 않았어도 중간에 올려 주면 원석이가 먼저 확인할 수 있습니다.
    (나중에 다시 올릴 때는 같은 이름으로 덮어쓰기)
  - 파일은 엑셀로 열어서 수정하지 마세요. 열어 보기만 하는 건 괜찮지만,
    저장하면 한글이 깨질 수 있습니다.

--------------------------------------------------
자주 생기는 문제
--------------------------------------------------
  - 어떤 줄에 "다운로드 실패"가 보임
    → 삭제·비공개된 영상일 수 있습니다. 그대로 두면 됩니다. 실패한 영상은
      다음에 run.bat 을 실행할 때 자동으로 다시 시도합니다.
  - "Sign in to confirm you're not a bot" 이 계속 나옴
    → 유튜브가 잠시 막은 것입니다. 창을 닫고 30분~1시간 뒤에 run.bat 을 다시 실행하세요.
  - "Run setup.bat first."
    → 2단계를 먼저 하세요.
  - 그 밖의 빨간 오류나 창이 바로 꺼짐
    → 창 화면을 캡처해서 단톡방에 올려 주세요.

  폴더 안의 파일(transcribe_shorts.py, assign_{member}.csv)은 고치지 마세요.
  세 명이 같은 설정으로 돌려야 결과를 하나의 자료로 합칠 수 있습니다.
"""


def main():
    import pandas as pd

    for member, name in KIT_MEMBERS.items():
        assign = ASSIGN / f"assign_{member}.csv"
        df = pd.read_csv(assign, encoding="utf-8-sig")
        hours = df["duration"].sum() / 3600
        files = {
            "setup.bat": SETUP_BAT.replace("{packages}", PACKAGES),
            "run.bat": RUN_BAT.replace("{member}", member),
            "README.txt": README.format(name=name, member=member, n=len(df), hours=hours,
                                               lo=hours * 0.36, hi=hours * 0.55),
        }
        out = ASSIGN / f"kit_{member}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for fname, text in files.items():
                # .bat은 메모장·cmd 호환을 위해 CRLF, ASCII만 사용. 안내서는 UTF-8(BOM)으로 메모장에서 한글이 보이게.
                data = text.replace("\r\n", "\n").replace("\n", "\r\n")
                enc = "ascii" if fname.endswith(".bat") else "utf-8-sig"
                z.writestr(f"kit_{member}/{fname}", data.encode(enc))
            z.write(ROOT / "scripts" / "transcribe_shorts.py", f"kit_{member}/transcribe_shorts.py")
            z.write(assign, f"kit_{member}/assign_{member}.csv")
        print(f"{out.name}: {len(df)}개, 오디오 {hours:.1f}시간")


if __name__ == "__main__":
    main()
