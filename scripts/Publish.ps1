[CmdletBinding()]
param([ValidatePattern('^[a-zA-Z0-9_-]{1,48}$')][string]$Name = ('preview-' + [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss')))
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $release = Join-Path $PWD "artifacts\$Name"
    if (Test-Path -LiteralPath $release) { throw 'Choose a fresh release name to preserve previous builds.' }
    & "$PSScriptRoot\Verify.ps1"
    $folder = Join-Path $release 'win-x64'
    New-Item -ItemType Directory -Path $folder | Out-Null
    dotnet publish .\src\InputX.App -c Release -r win-x64 --self-contained true --no-restore -p:DebugType=None -p:DebugSymbols=false -o $folder -v:q
    if ($LASTEXITCODE) { throw 'Publish failed' }

    # Publish into a new folder and reject unexpected files before adding our own notices.
    foreach ($file in (Get-ChildItem -LiteralPath $folder -Recurse -File -Force)) {
        if (($file.Extension -ne '.dll' -and $file.Name -notin 'InputX.App.exe','createdump.exe','InputX.App.deps.json','InputX.App.runtimeconfig.json') -or
            $file.Name -match 'Tests|TestHost|InputReceiver|InputLab|secret|profile|fixture|^p_|xunit') {
            throw "Unexpected publish content in $($file.Name)"
        }
        if ($file.Name -like 'InputX.*') {
            $bytes = [IO.File]::ReadAllBytes($file.FullName)
            foreach ($encoding in [Text.Encoding]::ASCII,[Text.Encoding]::Unicode) {
                if ($encoding.GetString($bytes) -match 'sk-[a-zA-Z0-9_-]{24,}|InputLab\.html|InputX\.InputReceiver|FixturePlanner') {
                    throw 'Review the application for excluded data.'
                }
            }
        }
    }
    $notices = New-Item -ItemType Directory -Path "$folder\notices"
    $assets = Get-Content src\InputX.App\obj\project.assets.json -Raw | ConvertFrom-Json
    $components = (Get-Content "$folder\InputX.App.deps.json" -Raw | ConvertFrom-Json).libraries.PSObject.Properties.Name
    foreach ($item in $components) {
        $id,$version = ($item -replace '^runtimepack\.','') -split '/'
        if ($id -like 'InputX.*') { continue }
        $package = $assets.packageFolders.PSObject.Properties.Name |
            ForEach-Object { Join-Path $_ "$id\$version" } |
            Where-Object { Test-Path -LiteralPath $_ -PathType Container } | Select-Object -First 1
        if (!$package) { throw "Missing metadata for $id $version" }
        [xml]$spec = Get-Content -LiteralPath "$package\$id.nuspec" -Raw -Encoding UTF8
        $meta = $spec.package.metadata
        @("$id $version",$meta.copyright,$meta.licenseUrl,'') |
            Add-Content -LiteralPath "$notices\Components.txt" -Encoding UTF8
        Get-ChildItem -LiteralPath $package -File |
            Where-Object { $_.Name -match '^(LICENSE(\.TXT)?|THIRD-PARTY-NOTICES\.TXT)$' } |
            ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination "$notices\$id-$($_.BaseName).txt" }
    }
    Copy-Item -LiteralPath 'docs\Player.txt' -Destination "$folder\Start here.txt"
    $hashes = Get-ChildItem -LiteralPath $folder -File -Recurse | Sort-Object FullName | ForEach-Object {
        "$((Get-FileHash -LiteralPath $_.FullName).Hash)  $($_.FullName.Substring($folder.Length+1))"
    }
    $hashes | Set-Content -LiteralPath "$release\files.sha256" -Encoding Ascii
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = "$release\InputX-win-x64.zip"
    [IO.Compression.ZipFile]::CreateFromDirectory($folder,$zip,[IO.Compression.CompressionLevel]::Optimal,$false)
    $hash = (Get-FileHash -LiteralPath $zip).Hash
    "$hash  InputX-win-x64.zip" | Set-Content -LiteralPath "$zip.sha256" -Encoding Ascii
    Write-Host "$folder\InputX.App.exe"
    Write-Host "$hash  $zip"
}
finally { Pop-Location }
