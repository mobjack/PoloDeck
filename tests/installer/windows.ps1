$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$work = Join-Path ([IO.Path]::GetTempPath()) ('PoloDeck test ' + [guid]::NewGuid().ToString('N') + ' ' + [char]0x00E9)
New-Item -ItemType Directory $work | Out-Null
$global:Calls = New-Object 'System.Collections.Generic.List[string]'
$global:FailOn = ''
$global:HealthFails = $false
$global:Dump = "-- Unicode fixture $([char]0x00E9)`nSELECT 1;"
function global:docker {
    $line = $args -join '|'
    $global:Calls.Add($line)
    $global:LASTEXITCODE = 0
    if ($global:FailOn -and $line.Contains($global:FailOn)) {
        $global:LASTEXITCODE = 19
        if ($line.Contains('pg_dump')) { 'partial dump' }
        return
    }
    if ($line.Contains('pg_dump')) { $global:Dump }
}
function global:Invoke-WebRequest {
    param($Uri, [switch]$UseBasicParsing, $TimeoutSec)
    if ($global:HealthFails) { throw 'synthetic health failure' }
    [pscustomobject]@{ StatusCode = 200 }
}
function global:Start-Sleep { param($Seconds) }
function Assert($Condition, $Message) { if (-not $Condition) { throw $Message } }
function Expect-Failure([scriptblock]$Action, $Message) {
    $failed = $false
    try { & $Action | Out-Null } catch { $failed = $true }
    Assert $failed $Message
}
try {
    $bundle = Join-Path $work 'bundle'
    New-Item -ItemType Directory $bundle | Out-Null
    Copy-Item (Join-Path $root 'deploy') $bundle -Recurse
    $zip = Join-Path $work 'installer.zip'
    Compress-Archive (Join-Path $bundle 'deploy') $zip
    $extract = Join-Path $work 'zip extracted'
    Expand-Archive $zip $extract
    $tar = Join-Path $work 'installer.tar.gz'
    & tar -czf $tar -C $bundle deploy
    Assert ($LASTEXITCODE -eq 0) 'tar creation failed'
    $tarExtract = Join-Path $work 'tar extracted'
    New-Item -ItemType Directory $tarExtract | Out-Null
    & tar -xzf $tar -C $tarExtract
    Assert ($LASTEXITCODE -eq 0) 'tar extraction failed'
    foreach ($dir in @($extract, $tarExtract)) {
        foreach ($name in @('install.ps1', 'install.sh', 'compose.yml', '.env.example')) {
            Assert (Test-Path (Join-Path (Join-Path $dir 'deploy') $name)) "Bundle missing $name"
        }
    }
    $deploy = Join-Path $extract 'deploy'
    $installer = Join-Path $deploy 'install.ps1'
    $tokens = $null; $errors = $null
    [void][Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$errors)
    Assert ($errors.Count -eq 0) 'Installer parse failed'
    $envFile = Join-Path $deploy '.env'
    & $installer install | Out-Null
    $initial = [IO.File]::ReadAllText($envFile)
    Assert ($initial -match 'POSTGRES_PASSWORD=[a-f0-9]{48}') 'Generated password missing'
    $callSummary = $global:Calls -join "`n"
    Assert ($callSummary.Contains("--project-directory|$deploy|--env-file|$envFile")) 'Path argument forwarding failed'
    Assert ($callSummary.Contains('up|-d|--remove-orphans')) 'Docker detached flag was consumed by PowerShell'
    Assert ($callSummary.Contains('config|--quiet')) 'Compose config not validated'
    Assert ($callSummary.Contains('run|--rm|polodeck-api|npx|prisma|migrate|deploy')) 'Migration command missing'
    Assert ($callSummary.IndexOf('|pull') -lt $callSummary.IndexOf('|migrate|deploy')) 'Migration ran before pull'
    & $installer install | Out-Null
    Assert ([IO.File]::ReadAllText($envFile) -eq $initial) 'Existing environment changed'
    & $installer update v0.2.0 | Out-Null
    $updated = [IO.File]::ReadAllText($envFile)
    Assert ($updated.Contains('POLODECK_VERSION=0.2.0')) 'Version prefix normalization failed'
    Assert (($updated -replace 'POLODECK_VERSION=0.2.0', 'POLODECK_VERSION=latest') -eq $initial) 'Update changed unrelated settings'
    foreach ($command in @('start', 'stop', 'status', 'uninstall')) { & $installer $command | Out-Null }
    Assert (-not (($global:Calls -join "`n") -match 'down\|-v')) 'Uninstall deletes database volume'
    foreach ($failure in @('info', 'config|--quiet', '|pull', '|migrate|deploy', 'up|-d|--remove-orphans')) {
        $global:FailOn = $failure
        $global:Calls.Clear()
        Expect-Failure { & $installer install } "Failure not propagated: $failure"
        if ($failure -eq '|pull') { Assert (-not (($global:Calls -join "`n").Contains('|migrate|deploy'))) 'Migration continued after pull failure' }
    }
    $global:FailOn = ''
    $global:HealthFails = $true
    Expect-Failure { & $installer start } 'Health timeout not propagated'
    $global:HealthFails = $false
    Expect-Failure { & $installer rollback } 'Missing rollback version accepted'
    Expect-Failure { & $installer invalid-command } 'Unknown command accepted'
    & $installer backup | Out-Null
    $backups = Join-Path $deploy 'backups'
    $backupFiles = @(Get-ChildItem $backups -Filter '*.sql')
    Assert ($backupFiles.Count -eq 1) 'Backup missing'
    Assert ([IO.File]::ReadAllText($backupFiles[0].FullName).Contains($global:Dump)) 'Backup Unicode content changed'
    Remove-Item $backupFiles[0].FullName
    $global:FailOn = 'pg_dump'
    Expect-Failure { & $installer backup } 'Failed dump reported success'
    Assert (@(Get-ChildItem $backups -File).Count -eq 0) 'Failed dump left apparent backup/partial file'
    Write-Output "PASS: Windows $($PSVersionTable.PSVersion) bundle/installer contract tests. Docker and HTTP MOCKED; no Docker Desktop lifecycle or database restore claim."
} finally {
    Remove-Item $work -Recurse -Force
    Remove-Item Function:\docker, Function:\Invoke-WebRequest, Function:\Start-Sleep -ErrorAction SilentlyContinue
}
