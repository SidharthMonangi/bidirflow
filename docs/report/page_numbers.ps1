param([string]$Doc, [string]$Out, [string]$Pdf = "")
# Opens the report in Word (read-only, no window) and writes {bookmark name: displayed page number} as JSON.
# Optionally also exports a PDF. Used between pass 1 and pass 2 of build_report.py.
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $d = $word.Documents.Open((Resolve-Path $Doc).Path, $false, $true)
    $d.Repaginate()
    $map = [ordered]@{}
    foreach ($bm in $d.Bookmarks) {
        if ($bm.Name -like "bm_*") { $map[$bm.Name] = $bm.Range.Information(1) }   # 1 = wdActiveEndAdjustedPageNumber
    }
    $map | ConvertTo-Json | Out-File -Encoding utf8 $Out
    "bookmarks: $($map.Count), pages: $($d.ComputeStatistics(2))"
    if ($Pdf) { $d.ExportAsFixedFormat($Pdf, 17); "pdf -> $Pdf" }
    $d.Close($false)
} finally {
    $word.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
