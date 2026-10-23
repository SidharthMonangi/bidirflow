param([string]$Python = "python", [string]$Pdf = "")
# Full two-pass build of the project report (Windows, needs Microsoft Word and python-docx).
#   .\docs\report\build.ps1
#   .\docs\report\build.ps1 -Pdf docs\report\BidirFlow_Project_Report.pdf
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$out = Join-Path $here "BidirFlow_Project_Report.docx"
$tmp = Join-Path $env:TEMP "bidirflow_report"
New-Item -ItemType Directory -Force $tmp | Out-Null
& $Python (Join-Path $here "build_report.py") --out (Join-Path $tmp "pass1.docx")
& (Join-Path $here "page_numbers.ps1") -Doc (Join-Path $tmp "pass1.docx") -Out (Join-Path $tmp "pages.json")
& $Python (Join-Path $here "build_report.py") --pages (Join-Path $tmp "pages.json") --out $out
if ($Pdf) { & (Join-Path $here "page_numbers.ps1") -Doc $out -Out (Join-Path $tmp "pages2.json") -Pdf ([IO.Path]::GetFullPath($Pdf)) }
"report -> $out"
