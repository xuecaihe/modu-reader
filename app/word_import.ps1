param(
    [Parameter(Mandatory=$true)][string]$Source,
    [Parameter(Mandatory=$true)][string]$OutputFile
)

$ErrorActionPreference = 'Stop'
try {
    $word = New-Object -ComObject Word.Application
} catch {
    exit 3
}
$document = $null
$documents = $null
$options = $null
$oldUpdate = $null
try {
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $options = $word.Options
    $oldUpdate = $options.UpdateLinksAtOpen
    $options.UpdateLinksAtOpen = $false
    $documents = $word.Documents
    $stage = "open"
    $document = $documents.Open($Source, $false, $true, $false)
    $stage = "export"
    if ([IO.Path]::GetExtension($OutputFile) -eq '.docx') {
        $document.SaveAs2($OutputFile, 12)
    } else {
        $document.ExportAsFixedFormat($OutputFile, 17)
    }
} catch {
    [Console]::Error.WriteLine("$stage $($_.InvocationInfo.ScriptLineNumber) $($_.Exception.GetType().Name) $($_.Exception.HResult) $($_.Exception.Message)")
    exit 2
} finally {
    if ($null -ne $document) {
        try { $document.Close(0) } catch {}
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($document)
    }
    if ($null -ne $options) {
        if ($null -ne $oldUpdate) {
            try { $options.UpdateLinksAtOpen = $oldUpdate } catch {}
        }
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($options)
    }
    if ($null -ne $documents) {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($documents)
    }
    try { $word.Quit(0) } catch {}
    [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($word)
}
