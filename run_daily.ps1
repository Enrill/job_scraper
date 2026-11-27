Set-Location -Path $PSScriptRoot
New-Item -ItemType Directory -Force -Path "logs" | Out-Null
$log = "logs\run_daily.log"
"===== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 시작 =====" | Out-File -Append -Encoding utf8 $log
$prompt = "CLAUDE.md 지시사항대로 오늘자 공고를 찾아서 구글시트를 업데이트해줘"
& claude -p $prompt --dangerously-skip-permissions *>> $log
# 실행 중 최상위에 생긴 파일을 기능별 폴더로 자동 정리 (scripts/organize_files.py)
$env:PYTHONIOENCODING = "utf-8"
& python scripts\organize_files.py *>> $log
# 코드 변경분만 GitHub에 커밋·푸시 (개인정보 패턴이 보이면 중단 — scripts/git_sync.py)
& python scripts\git_sync.py *>> $log
"===== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 종료 =====" | Out-File -Append -Encoding utf8 $log
