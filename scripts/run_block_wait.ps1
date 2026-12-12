<#
대기열 묶음을 하나 또는 여러 개 차례로 끝날 때까지 돌린다. 사용량 한도로 멈추면 5시간 사용 창이 풀릴 때까지
기다렸다가 같은 묶음부터 다시 실행한다. 묶음마다 끝나면 export까지 한다.

- 창은 '한도가 풀린 뒤 처음 실행을 시작한 시각'부터 5시간으로 본다(첫 요청이 창을 연다).
  그 시각이 이미 지났는데 한도가 남아 있으면 30분 뒤 다시 시도한다
- 끝난 영상은 llm_classify.py가 건너뛴다. 그래서 이미 끝난 묶음을 다시 넣어도 새로 분류하지 않고
  export만 다시 한다(같은 PC·같은 tag일 때). 다른 PC나 계정이 맡은 묶음은 넣지 않는다

사용 (C:\llm_run 에서)
  powershell -ExecutionPolicy Bypass -File scripts\run_block_wait.ps1 -Block 5 -ConfigDir C:\claude_cls
  powershell -ExecutionPolicy Bypass -File scripts\run_block_wait.ps1 -Block "5,6,7" -ConfigDir C:\claude_cls

  -Block       묶음 번호. 쉼표로 여러 개 (5 → data\llm_blocks\block_05.csv, tag q05). 적은 순서대로 돈다
  -ConfigDir   분류용 설정 폴더
  -WindowHours 사용 창 길이 (기본 5시간)
  -MarginMin   여유 (기본 5분)
  -MaxRounds   전체 실행 횟수 상한 (기본 60). 넘으면 멈추고 사람이 본다

멈추는 경우: 모든 묶음 끝(정상), 로그인 필요, 상한 초과. 한도가 아닌 오류(5번 연속 오류)는 30분 뒤 다시 시도한다.
기다리는 동안 PC가 절전으로 들어가지 않게 한다(창을 닫거나 PC를 끄면 멈춘다).
기록: output\llm\wait_log.txt
#>
param(
    [Parameter(Mandatory = $true)][string]$Block,   # "5" 또는 "5,6,7" (-File로 실행하면 배열이 문자열로 들어옴)
    [Parameter(Mandatory = $true)][string]$ConfigDir,
    [double]$WindowHours = 5,
    [int]$MarginMin = 5,
    [int]$MaxRounds = 60
)

$ErrorActionPreference = "Continue"   # 5.1에서 python의 stderr가 오류로 바뀌어 멈추지 않게
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$Blocks = @($Block -split "[,\s]+" | Where-Object { $_ } | ForEach-Object { [int]$_ })
New-Item -ItemType Directory -Force "output\llm" | Out-Null

foreach ($n in $Blocks) {
    $f = "data\llm_blocks\block_{0:D2}.csv" -f $n
    if (-not (Test-Path $f)) { Write-Host "$f 가 없음"; exit 1 }
}

# 절전 막기 (이 창이 열려 있는 동안만)
Add-Type -Namespace W -Name P -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
[void][W.P]::SetThreadExecutionState([uint32]2147483649)   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED

function Write-Log($msg) {
    $line = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $msg
    Write-Host $line
    Add-Content -Path "output\llm\wait_log.txt" -Value $line -Encoding UTF8
}

function Get-NextReset($start) {
    $next = $start.AddHours($WindowHours).AddMinutes($MarginMin)
    if ($next -le (Get-Date)) { $next = (Get-Date).AddMinutes(30) }   # 창 계산이 어긋났으면 30분 간격으로 다시 시도
    return $next
}

$round = 0
$windowStart = Get-Date
Write-Log ("시작: 묶음 {0}" -f ($Blocks -join ", "))
foreach ($n in $Blocks) {
    $b = "{0:D2}" -f $n
    $ids = "data\llm_blocks\block_$b.csv"
    $tag = "q$b"
    while ($true) {
        $round++
        if ($round -gt $MaxRounds) {
            Write-Log "전체 $MaxRounds 회 실행해도 끝나지 않아 멈춤 (block_$b 진행 중). 화면과 wait_log.txt 를 원석에게 보낸다"
            exit 1
        }
        Write-Log "실행 $round 회차: block_$b (tag $tag)"
        $out = & python -I scripts\llm_classify.py run --backend cli --set ids --ids $ids --allow-test --tag $tag --config-dir $ConfigDir 2>&1 |
            ForEach-Object { Write-Host $_; $_ }
        $code = $LASTEXITCODE
        $text = ($out | Out-String)

        if ($code -eq 0) {
            & python -I scripts\llm_classify.py export --tag $tag
            Write-Log "block_$b 끝, export 완료. block_log.csv 에 끝난 시각과 ok·check_fail 수를 적는다"
            break
        }
        if ($text -match "로그인") {
            Write-Log "로그인 필요로 멈춤 (block_$b). 로그인한 뒤 남은 묶음으로 다시 실행한다"
            exit 1
        }
        if ($text -match "사용량 한도") {
            $next = Get-NextReset $windowStart
            Write-Log ("사용량 한도. {0:MM-dd HH:mm} 까지 기다렸다가 block_$b 부터 다시 실행" -f $next)
        }
        elseif ($code -eq 2) {
            $next = (Get-Date).AddMinutes(30)
            Write-Log ("오류로 멈춤. {0:HH:mm} 에 block_$b 다시 시도" -f $next)
        }
        else {
            Write-Log "예상하지 못한 종료(코드 $code, block_$b). 화면을 확인한다"
            exit 1
        }
        while ((Get-Date) -lt $next) { Start-Sleep -Seconds 60 }
        $windowStart = Get-Date      # 기다린 뒤 처음 실행이 새 창을 연다
    }
}
Write-Log ("모든 묶음 끝: {0}" -f ($Blocks -join ", "))
[void][W.P]::SetThreadExecutionState([uint32]2147483648)
exit 0
