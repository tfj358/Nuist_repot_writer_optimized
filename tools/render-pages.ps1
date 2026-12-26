param([string]$Pdf, [string]$Destination, [int]$Width = 1440, [string]$PageList = "")
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$operation = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }
function Await-Result($Job, $Type) {
    $task = $operation.MakeGenericMethod($Type).Invoke($null, @($Job))
    $task.GetAwaiter().GetResult()
}
$file = Await-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Pdf)) ([Windows.Storage.StorageFile])
$doc = Await-Result ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
$indices = if ($PageList) {
    Get-Content -LiteralPath $PageList | ForEach-Object { ([int]$_) - 1 }
} else { 0..($doc.PageCount - 1) }
foreach ($i in $indices) {
    if ($i -lt 0 -or $i -ge $doc.PageCount) { throw 'Page out of range' }
    $page = $doc.GetPage($i)
    $stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
    try {
        $options = [Windows.Data.Pdf.PdfPageRenderOptions]::new()
        $options.DestinationWidth = $Width
        $action = $page.RenderToStreamAsync($stream, $options)
        $asAction = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' }
        $asAction.Invoke($null, @($action)).GetAwaiter().GetResult() | Out-Null
        $stream.Seek(0)
        $output = [IO.File]::Create((Join-Path $Destination ('page-{0:D4}.png' -f ($i+1))))
        try { [IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream).CopyTo($output) }
        finally { $output.Dispose() }
    } finally {
        $stream.Dispose()
        $page.Dispose()
    }
}
[Console]::WriteLine($doc.PageCount)
# This helper runs in its own process. WinRT PDF workers can delay CLR shutdown.
[Environment]::Exit(0)
