$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Process-State.ps1')
$Fixture = '[{"value":[{"value":[{"Id":1,"Started":"123","Executable":"C:\\test\\python.exe","Service":"backend"}],"Count":1}],"Count":1},{"Id":2,"Started":"456","Executable":"C:\\test\\python.exe","Service":"backend"},{"Id":3},{"Id":0,"Started":"789","Executable":"C:\\test\\python.exe","Service":"backend"}]' | ConvertFrom-Json
$Records = @(ConvertTo-OwnedProcessRecords $Fixture)
if ($Records.Count -ne 2 -or $Records[0].Id -ne 1 -or $Records[1].Id -ne 2) {
    throw 'Wrapped/flat process identity normalization failed.'
}
if (@(ConvertTo-OwnedProcessRecords @()).Count -ne 0) { throw 'Empty state failed.' }
Write-Host 'Process-state regression passed (wrapped, flat, invalid and empty records).'
