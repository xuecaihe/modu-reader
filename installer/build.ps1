param(
    [Parameter(Mandatory=$true)][string]$Compiler,
    [Parameter(Mandatory=$true)][string]$Bootstrapper,
    [Parameter(Mandatory=$true)][string]$OutputDir
)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$OutputDir=[IO.Path]::GetFullPath($OutputDir)
if([IO.Path]::GetPathRoot($root) -ne 'D:\' -or [IO.Path]::GetPathRoot($OutputDir) -ne 'D:\'){throw 'Installer build output must use drive D.'}
$work=Join-Path $root ('temp\installer-'+[Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work,$OutputDir -Force | Out-Null
$env:TEMP=$work
$env:TMP=$work
$env:TMPDIR=$work
$sig=Get-AuthenticodeSignature -LiteralPath $Bootstrapper
if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike '*Microsoft Corporation*'){throw 'Invalid Microsoft bootstrapper signature.'}
Copy-Item -LiteralPath $Bootstrapper -Destination (Join-Path $work 'MicrosoftEdgeWebview2Setup.exe')
$payload=Join-Path $work 'payload'
New-Item -ItemType Directory -Path $payload | Out-Null
foreach($folder in 'app','web','demo','tools','desktop','desktop-bin'){
 Copy-Item -LiteralPath (Join-Path $root $folder) -Destination $payload -Recurse
}
foreach($name in 'LICENSE','README.md','THIRD_PARTY.md','双击启动.cmd','setup.cmd'){
 Copy-Item -LiteralPath (Join-Path $root $name) -Destination $payload
}
$pythonZip=Join-Path $root '.runtime-cache\python.zip'
if(!(Test-Path -LiteralPath $pythonZip)){throw 'Run setup.cmd api to prepare the pinned Python runtime first.'}
if((Get-FileHash -LiteralPath $pythonZip -Algorithm SHA256).Hash -ne '90B4E5B9898B72D744650524BFF92377C367F44BD5FBD09E3148656C080AD907'){throw 'Invalid Python package.'}
$py=Join-Path $payload 'python'
Expand-Archive -LiteralPath $pythonZip -DestinationPath $py
@('python313.zip','.','../app') | Set-Content -LiteralPath (Join-Path $py 'python313._pth') -Encoding ascii
# Inno Setup 6 detects UTF-8 scripts by their BOM.
$script=Join-Path $work 'Modu.iss'
$definition=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Modu.iss'))
$version=[regex]::Match($definition,'(?m)^#define AppVersion "([0-9]+\.[0-9]+\.[0-9]+)"').Groups[1].Value
if(!$version){throw 'Installer version is missing from Modu.iss.'}
$filename="Modu-Setup-$version-x64.exe"
[IO.File]::WriteAllText($script,$definition,[Text.UTF8Encoding]::new($true))
& $Compiler "/DStage=$work" "/DOutput=$work" $script
if($LASTEXITCODE -ne 0){throw 'Installer compiler failed.'}
$installer=Join-Path $OutputDir $filename
$payloadExe=Join-Path $work $filename
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /codepage:65001 "/out:$installer" "/win32icon:$root\web\modu.ico" "/resource:$payloadExe,ModuPayload" /reference:System.Windows.Forms.dll (Join-Path $PSScriptRoot 'SetupLauncher.cs')
if($LASTEXITCODE -ne 0){throw 'Installer launcher build failed.'}
$sha=(Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
"$sha  $([IO.Path]::GetFileName($installer))" | Set-Content -LiteralPath ($installer+'.sha256') -Encoding ascii
Get-Item -LiteralPath $installer
