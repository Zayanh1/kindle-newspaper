# Started by the Windows task "The Brief" every morning. Output goes to daily.log as it happens.
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = 1
$env:PYTHONUNBUFFERED = 1
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
"== $(Get-Date -Format s)" | Add-Content daily.log -Encoding utf8
$code = 1
if (Test-Path .\.venv\Scripts\python.exe) {
    & .\.venv\Scripts\python.exe daily.py 2>&1 | ForEach-Object { "$_" | Add-Content daily.log -Encoding utf8 }
    $code = $LASTEXITCODE
} else {
    "The .venv folder is missing. See the README." | Add-Content daily.log -Encoding utf8
}
"exit $code" | Add-Content daily.log -Encoding utf8
exit $code
