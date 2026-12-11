# Create a consistent, timestamped backup of the ResolveIQ stack (Windows).
#
#   .\scripts\backup.ps1
#   .\scripts\backup.ps1 -BackupDir D:\secure\resolveiq
#
# Requires Docker Desktop and the running Compose stack. Produces the same
# three files as scripts/backup.sh: a PostgreSQL dump, an application-data
# archive (Chroma index, checkpoints, uploads) and a manifest.
[CmdletBinding()]
param(
    [string]$BackupDir = "backups",
    [string]$DbContainer = "defaultproject-db-1",
    [string]$AppContainer = "defaultproject-app-1",
    [string]$Database = "resolveiq",
    [string]$DbUser = "resolveiq"
)

$ErrorActionPreference = "Stop"
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$abs = (Resolve-Path $BackupDir).Path

Write-Host "==> Dumping PostgreSQL ($Database)"
$remoteDump = "/tmp/resolveiq-$stamp.sql"
docker exec $DbContainer pg_dump -U $DbUser -d $Database --no-owner --no-privileges -f $remoteDump
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
docker cp "${DbContainer}:$remoteDump" (Join-Path $abs "postgres-$stamp.sql")
docker exec $DbContainer rm -f $remoteDump | Out-Null

Write-Host "==> Archiving application data"
$remoteArchive = "/tmp/resolveiq-$stamp.tgz"
docker exec $AppContainer tar czf $remoteArchive -C /app/backend data
if ($LASTEXITCODE -ne 0) { throw "application data archive failed" }
docker cp "${AppContainer}:$remoteArchive" (Join-Path $abs "app-data-$stamp.tgz")
docker exec $AppContainer rm -f $remoteArchive | Out-Null

$commit = "unknown"
try { $commit = (git rev-parse HEAD 2>$null) } catch { }

@(
    "created_utc=$stamp"
    "git_commit=$commit"
    "database=$Database"
    "postgres=$BackupDir/postgres-$stamp.sql"
    "app_data=$BackupDir/app-data-$stamp.tgz"
) | Set-Content -Encoding utf8 (Join-Path $abs "manifest-$stamp.txt")

foreach ($file in @("postgres-$stamp.sql", "app-data-$stamp.tgz")) {
    $path = Join-Path $abs $file
    if (-not (Test-Path $path) -or (Get-Item $path).Length -eq 0) {
        throw "backup artefact missing or empty: $file"
    }
}

Write-Host "==> Backup complete: $stamp"
Get-ChildItem (Join-Path $abs "*$stamp*") | ForEach-Object { "{0}  {1:N0} bytes" -f $_.Name, $_.Length }
