param([string]$LanguageTag = 'en-US', [switch]$ListLanguages)
# Decode one PNG in memory using an installed Windows OCR language.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$script:taskAdapter = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-ReaderOperation([object]$Operation, [Type]$ResultType) {
    $task = $script:taskAdapter.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    return $task.GetAwaiter().GetResult()
}
if ($ListLanguages) {
    $languages = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object {
        [PSCustomObject]@{ tag = $_.LanguageTag; name = $_.DisplayName }
    })
    ConvertTo-Json -InputObject $languages -Compress
    exit
}
$language = [Windows.Globalization.Language]::new($LanguageTag)
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if (-not $engine) { exit 3 }
$sourceStream = [Console]::OpenStandardInput()
$buffer = [IO.MemoryStream]::new()
$sourceStream.CopyTo($buffer)
$stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($stream.GetOutputStreamAt(0))
$writer.WriteBytes($buffer.ToArray())
$null = Wait-ReaderOperation $writer.StoreAsync() ([uint32])
$stream.Seek(0)
$decoder = Wait-ReaderOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Wait-ReaderOperation $decoder.GetSoftwareBitmapAsync() ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Wait-ReaderOperation $engine.RecognizeAsync($bitmap) ([Windows.Media.Ocr.OcrResult])
$rows = foreach ($line in $result.Lines) {
    $words = foreach ($word in $line.Words) {
        $rect = $word.BoundingRect
        ,@($word.Text, $rect.X, $rect.Y, ($rect.X + $rect.Width), ($rect.Y + $rect.Height))
    }
    [PSCustomObject]@{ words = @($words) }
}
[PSCustomObject]@{ w = $bitmap.PixelWidth; h = $bitmap.PixelHeight; lines = @($rows) } | ConvertTo-Json -Depth 6 -Compress
$bitmap.Dispose()
$writer.Dispose()
$stream.Dispose()
$buffer.Dispose()
