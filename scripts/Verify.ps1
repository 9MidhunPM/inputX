[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $layers = @{
        'InputX.Core' = @()
        'InputX.AI' = @('InputX.Core')
        'InputX.Windows' = @('InputX.Core')
        'InputX.App' = @('InputX.Core','InputX.AI','InputX.Windows')
    }
    foreach ($name in $layers.Keys) {
        [xml]$project = Get-Content -Raw -LiteralPath "src/$name/$name.csproj"
        foreach ($reference in $project.SelectNodes('//ProjectReference')) {
            $path = (Resolve-Path -LiteralPath "src/$name/$($reference.Include)").Path
            $dependency = [IO.Path]::GetFileNameWithoutExtension($path)
            if ($dependency -notin $layers[$name] -or $path -ne (Join-Path $PWD "src\$dependency\$dependency.csproj")) {
                throw "Unexpected project reference in $name"
            }
        }
    }
    $source = Get-ChildItem src -File -Recurse -Include *.cs,*.xaml,*.csproj,*.txt |
        Where-Object { $_.FullName -notmatch '[\\/](obj|bin)[\\/]' }
    $forbidden = 'Minecraft|Mineflayer|Baritone|Lunar Client|InputLab|InputReceiver|FixturePlanner|ProcessName|ReadProcessMemory|WriteProcessMemory|SetWindowsHookEx|sk-[a-zA-Z0-9_-]{24,}'
    foreach ($file in $source) {
        if (Select-String -LiteralPath $file.FullName -Quiet -Pattern $forbidden) { throw "Review production boundary in $($file.Name)" }
        if ($file.FullName -ne (Join-Path $PWD 'src\InputX.Windows\Win32Output.cs') -and
            (Select-String -LiteralPath $file.FullName -Quiet -Pattern '\bSendInput\b|\bkeybd_event\b|\bmouse_event\b')) {
            throw "Native dispatch outside the output port in $($file.Name)"
        }
    }
    dotnet restore .\InputX.slnx --locked-mode
    if ($LASTEXITCODE) { throw 'Locked restore failed' }
    dotnet build .\InputX.slnx -c Release --no-restore -v:q
    if ($LASTEXITCODE) { throw 'Build failed' }
    # ContractTests checks the example documents and rejection cases in this run.
    dotnet test .\InputX.slnx -c Release --no-build --filter 'Category!=Device&Category!=LiveApi' -v:minimal
    if ($LASTEXITCODE) { throw 'Offline verification failed' }
}
finally { Pop-Location }
