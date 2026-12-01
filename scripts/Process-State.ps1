function ConvertTo-OwnedProcessRecords($Records) {
    # Older PowerShell serialization can wrap an array in value/Count objects.
    # Unwrap those records, but never relax the identity required for stopping.
    foreach ($Record in @($Records)) {
        if ($null -eq $Record) { continue }
        if ($Record.PSObject.Properties['value'] -and !$Record.PSObject.Properties['Id']) {
            ConvertTo-OwnedProcessRecords $Record.value
        } elseif ($Record.PSObject.Properties['Id'] -and
                  $Record.PSObject.Properties['Started'] -and
                  $Record.PSObject.Properties['Executable'] -and
                  $Record.PSObject.Properties['Service'] -and
                  $Record.Id -match '^\d+$' -and [long]$Record.Id -gt 0 -and
                  $Record.Started -match '^\d+$' -and
                  ![string]::IsNullOrWhiteSpace($Record.Executable)) {
            $Record
        }
    }
}
