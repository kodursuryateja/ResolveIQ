# Restore a backup produced by scripts/backup.ps1 (Windows).
#
#   # drill into an isolated database (safe):
#   .\scripts\restore.ps1 -Stamp 20261210T101500Z -Database resolveiq_restore_drill -Recreate -Force
#
#   # restore the live stack (destructive; requires confirmation):
#   .\scripts\restore.ps1 -Stamp 20261210T101500Z -RestoreAppData
#
# -Recreate drops and recreates the target database first. Without -Force the
# script asks you to type the backup stamp. Application data is only replaced
# when -RestoreAppData is passed, because a drill usually restores the database
# into another name and must not touch the live application directory.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Stamp,
    [string]$BackupDir = "backups",
    [string]$DbContainer = "defaultproject-db-1",
    [string]$AppContainer = "defaultproject-app-1",
    [string]$Database = "resolveiq",
    [string]$DbUser = "resolveiq",
    [switch]$Recreate,
    [switch]$RestoreAppData,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$abs = (Resolve-Path $BackupDir).Path
$dump = Join-Path $abs "postgres-$Stamp.sql"
$data = Join-Path $abs "app-data-$Stamp.tgz"
if (-not (Test-Path $dump)) { throw "missing $dump" }
if (-not (Test-Path $data)) { throw "missing $data" }

if (-not $Force) {
    Write-Host "This will REPLACE database '$Database' with $dump"
    if ($RestoreAppData) { Write-Host "and replace /app/backend/data with $data" }
    $answer = Read-Host "Type the backup stamp to continue"
    if ($answer -ne $Stamp) { throw "aborted" }
}

if ($Recreate) {
    Write-Host "==> Recreating database $Database"
    docker exec $DbContainer psql -U $DbUser -d postgres -v ON_ERROR_STOP=1 -c `
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$Database' AND pid <> pg_backend_pid();" | Out-Null
    docker exec $DbContainer psql -U $DbUser -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS `"$Database`";" | Out-Null
    docker exec $DbContainer psql -U $DbUser -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE `"$Database`";" | Out-Null
}

Write-Host "==> Restoring PostgreSQL into $Database"
$remote = "/tmp/restore-$Stamp.sql"
docker cp $dump "${DbContainer}:$remote"
docker exec $DbContainer psql -U $DbUser -d $Database -v ON_ERROR_STOP=1 -f $remote
if ($LASTEXITCODE -ne 0) { throw "psql restore failed" }
docker exec $DbContainer rm -f $remote | Out-Null

if ($RestoreAppData) {
    Write-Host "==> Restoring application data"
    $remoteArchive = "/tmp/restore-$Stamp.tgz"
    docker cp $data "${AppContainer}:$remoteArchive"
    docker exec $AppContainer sh -c "rm -rf /app/backend/data/*"
    docker exec $AppContainer tar xzf $remoteArchive -C /app/backend
    docker exec $AppContainer rm -f $remoteArchive | Out-Null
    Write-Host "==> Restarting application"
    docker restart $AppContainer | Out-Null
}

Write-Host "==> Restore complete. Verify /api/ready before trusting the stack."
