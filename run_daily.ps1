# Started by the Windows task "The Brief" every morning. Output goes to daily.log.
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = 1
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
$out = & .\.venv\Scripts\python.exe make_paper.py 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
if ($code -eq 0) {
    $out = @($out) + @(& .\.venv\Scripts\python.exe send.py 2>&1 | ForEach-Object { "$_" })
    $code = $LASTEXITCODE
}
@("== $(Get-Date -Format s)") + $out + "exit $code" | Add-Content daily.log -Encoding utf8
exit $code
