[CmdletBinding()]
param([switch]$RecordResult)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & "$PSScriptRoot\Verify.ps1"
    $target = 'net10.0-windows10.0.22621.0'
    $receiver = Resolve-Path "tests\InputX.InputReceiver\bin\Release\$target\InputX.InputReceiver.exe"
    $app = Resolve-Path "src\InputX.App\bin\Release\$target\InputX.App.exe"
    # Both are interactive. The operator independently selects a target and arms.
    Start-Process -FilePath $receiver.Path
    Start-Process -FilePath $app.Path -ArgumentList '--access'
    Write-Host @"
Only test the isolated receiver. Select Input receiver, teach one unused key and
check its rehearsal. Open the rail disarmed. Keep the receiver in front.
Clear counters. Arm and tap the approved tile ten times. Check 10 downs, 10 ups,
no repeats, no pointer events, no unmatched downs. Try focus loss, the local
Stop and the configured emergency shortcut separately. Confirm no stuck key
or automatic re-arm. Stop before returning here. Record failures as failures.
"@
    if ($RecordResult) {
        $record = [ordered]@{ utc = [DateTime]::UtcNow.ToString('o')
            app = (Get-FileHash -LiteralPath ([IO.Path]::ChangeExtension($app.Path,'dll'))).Hash }
        foreach ($label in 'tenPairs','noLeaks','focusLoss','localStop','shortcutStop','noStuckKey') {
            $result = Read-Host "$label [pass/fail/untested]"
            if ($result -notin 'pass','fail','untested') { $result = 'untested' }
            $record[$label] = $result
        }
        if ((Read-Host 'Save this anonymous operator report locally [yes/no]') -eq 'yes') {
            [void][IO.Directory]::CreateDirectory((Join-Path $PWD 'artifacts'))
            $report = "artifacts\receiver-$([Guid]::NewGuid().ToString('N')).json"
            $record | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath $report
            Write-Host "Saved $report"
        }
    }
}
finally { Pop-Location }
