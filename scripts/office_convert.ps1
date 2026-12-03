# Word(설치된 MS Word)로 문서 변환 — 이력서·자기소개서 제출용
#   HTML → Word : powershell -File scripts/office_convert.ps1 html2docx <입력.html> <출력.docx>
#   Word → PDF  : powershell -File scripts/office_convert.ps1 docx2pdf  <입력.docx> <출력.pdf>
# 사용자는 .docx를 Word에서 직접 고치고, 최종 제출할 때만 docx2pdf로 PDF를 만든다.
param(
  [Parameter(Mandatory)][ValidateSet('html2docx','docx2pdf')][string]$Mode,
  [Parameter(Mandatory)][string]$In,
  [Parameter(Mandatory)][string]$Out
)
$ErrorActionPreference = 'Stop'
$In  = (Resolve-Path $In).Path
$Out = [IO.Path]::GetFullPath($Out)
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
  $doc = $word.Documents.Open($In, $false, $true)   # ConfirmConversions=false, ReadOnly=true
  if ($Mode -eq 'html2docx') {
    $doc.ActiveWindow.View.Type = 3                   # 인쇄 모양 보기
    # 링크로 들어온 사진을 문서 안에 포함
    foreach ($s in @($doc.InlineShapes)) {
      if ($s.LinkFormat) { $s.LinkFormat.SavePictureWithDocument = $true; $s.LinkFormat.BreakLink() }
    }
    $ps = $doc.PageSetup
    $ps.PaperSize    = 7                               # A4
    $ps.TopMargin    = $word.MillimetersToPoints(18)
    $ps.BottomMargin = $word.MillimetersToPoints(16)
    $ps.LeftMargin   = $word.MillimetersToPoints(18)
    $ps.RightMargin  = $word.MillimetersToPoints(18)
    $doc.SaveAs2($Out, 16)                             # wdFormatDocumentDefault (.docx)
  } else {
    $doc.ExportAsFixedFormat($Out, 17)                 # wdExportFormatPDF
  }
  $pages = $doc.ComputeStatistics(2)
  $doc.Close($false)
  Write-Output "OK $Mode pages=$pages -> $Out"
} finally {
  $word.Quit()
}
