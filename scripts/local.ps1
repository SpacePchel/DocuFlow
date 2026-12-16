param(
  [ValidateSet('start','demo','stop','verify-demo','test','pilot','prepare','record')]
  [string]$Action='start'
)
$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$hash=[Security.Cryptography.SHA256]::Create()
$key=[BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToLowerInvariant()))).Replace('-','').Substring(0,12)
$runtime=Join-Path $env:LOCALAPPDATA "DocuFlow\$key"
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
Write-Host "DocuFlow runtime $runtime"
function Assert-ExitCode {
    if($LASTEXITCODE -ne 0){ throw "Command failed ($LASTEXITCODE)" }
}
if ($Action -eq 'stop' -and !(Test-Path "$runtime\.venv\Scripts\python.exe")) {return}
if ($Action -ne 'stop'){
  # Keep user data and executables outside Controlled Windows folders.
  robocopy.exe $root $runtime /E /R:1 /W:1 /NJH /NJS /NDL /NFL /NP /XD .venv .local node_modules .git __pycache__ .pytest_cache .ruff_cache .mypy_cache dist /XF *.zip *.log .env | Out-Null
  if ($LASTEXITCODE -gt 7){throw "Copy failed ($LASTEXITCODE)"}
}
Push-Location $runtime
try {
  $python="$runtime\.venv\Scripts\python.exe"
  $env:PATH="$runtime\.venv\Scripts;"+$env:PATH
  $env:PLAYWRIGHT_BROWSERS_PATH="$runtime\.local\browsers"
  if($Action -eq 'stop'){
    & $python -m scripts.launch stop
    Assert-ExitCode
    return
  }
  [IO.Directory]::CreateDirectory("$runtime\.local") | Out-Null
  $stamp=(Get-FileHash requirements.txt).Hash+(Get-FileHash package-lock.json).Hash
  if(!(Test-Path $python) -or !(Test-Path node_modules\.bin\vite.cmd) -or !(Test-Path .local\stamp) -or (Get-Content .local\stamp -Raw).Trim() -ne $stamp){
    if(Get-Command uv -ErrorAction SilentlyContinue){
      if(!(Test-Path $python)){uv venv --python 3.11 .venv;Assert-ExitCode}
      uv pip install --python $python -r requirements.txt
    }else{
      if(!(Test-Path $python)){py -3.11 -m venv .venv;Assert-ExitCode}
      & $python -m pip install -r requirements.txt
    }
    Assert-ExitCode
    npm.cmd ci --no-fund --no-audit
    Assert-ExitCode
    Set-Content -Path .local\stamp -Encoding ascii -Value $stamp
  }
  npm.cmd run build
  Assert-ExitCode
  if($Action -eq 'prepare'){return}
  if($Action -eq 'record'){
    & $python -m playwright install ffmpeg
    Assert-ExitCode
  }
  & $python -m scripts.launch $Action
  Assert-ExitCode
}finally{
  Pop-Location
}
