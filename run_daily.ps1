# Started by the Windows task "The Brief" every morning. Output goes to daily.log.
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = 1
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
$out = & .\.venv\Scripts\python.exe daily.py 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
@("== $(Get-Date -Format s)") + $out + "exit $code" | Add-Content daily.log -Encoding utf8
exit $code
