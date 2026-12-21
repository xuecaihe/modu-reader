param([string]$Package)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ([IO.Path]::GetPathRoot($root) -ne 'D:\') { throw 'Build Modu on drive D:.' }
$cache = Join-Path $root 'temp\webview2'
$bin = Join-Path $root 'desktop-bin'
New-Item -ItemType Directory -Path $cache,$bin -Force | Out-Null
$env:TEMP=$cache
$env:TMP=$cache
$env:TMPDIR=$cache
$version = '1.0.4402.50'
$expected = 'CE932A5FC2E49A050839434EEC3D31F8FF0B7CB8E2FFCC79CB541B256F4B1F2B'
if (!$Package) {
    $Package = Join-Path $cache "microsoft.web.webview2.$version.nupkg"
    if (!(Test-Path -LiteralPath $Package)) {
        $url = "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg"
        $partial = $Package + '.part'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $partial -TimeoutSec 90
        if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ne $expected) { throw 'WebView2 package integrity check failed.' }
        Move-Item -LiteralPath $partial -Destination $Package
    }
}
if ((Get-FileHash -LiteralPath $Package -Algorithm SHA256).Hash -ne $expected) { throw 'WebView2 package integrity check failed.' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$files = @('lib/net462/Microsoft.Web.WebView2.Core.dll','lib/net462/Microsoft.Web.WebView2.WinForms.dll','runtimes/win-x64/native/WebView2Loader.dll','LICENSE.txt')
$archive = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Package).Path)
try {
    foreach ($file in $files) {
        $entry = $archive.GetEntry($file)
        if (!$entry) { throw "Missing WebView2 SDK component: $file" }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,(Join-Path $bin $entry.Name),$true)
    }
}
finally { $archive.Dispose() }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$argsCsc = @('/nologo','/target:winexe','/platform:x64','/codepage:65001',"/out:$bin\Modu.exe","/win32icon:$root\web\modu.ico","/win32manifest:$PSScriptRoot\Modu.manifest",'/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll',"/reference:$bin\Microsoft.Web.WebView2.Core.dll","/reference:$bin\Microsoft.Web.WebView2.WinForms.dll",(Join-Path $PSScriptRoot 'Desktop.cs'))
& $csc @argsCsc
if ($LASTEXITCODE -ne 0) { throw 'Desktop build failed.' }
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "Modu.exe.config") -Destination $bin
Write-Output (Join-Path $bin 'Modu.exe')
