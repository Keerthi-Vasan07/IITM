
$ErrorActionPreference = "Stop"

$repo = "https://github.com/Keerthi-Vasan07/IITM.git"
$branch = "second"
$root = (Resolve-Path $PSScriptRoot).Path
$gitExe = (Get-Command git.exe -ErrorAction Stop).Source

Set-Location $root

Write-Host "`n===== IITM GITHUB PUSH =====" -ForegroundColor Cyan
Write-Host "Project: $root"

# Verify exact repository location
if (!(Test-Path (Join-Path $root ".git"))) {
    $parent = Split-Path $root -Parent
    if (Test-Path (Join-Path $parent ".git")) {
        throw "Parent directory is already a Git repository. Aborting."
    }

    Write-Host "Initializing Git..."
    & $gitExe init
    if ($LASTEXITCODE -ne 0) { throw "Git init failed." }
}

# Check repository root without invoking Git
$gitRoot = (& $gitExe rev-parse --show-toplevel 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or (Resolve-Path $gitRoot).Path -ne $root) {
    throw "Git root does not match project root. Aborting."
}

# Configure identity
$name = (& $gitExe config user.name 2>$null | Out-String).Trim()
if (!$name) {
    $name = Read-Host "Git username"
    & $gitExe config user.name $name
}

$email = (& $gitExe config user.email 2>$null | Out-String).Trim()
if (!$email) {
    $email = Read-Host "Git email"
    & $gitExe config user.email $email
}

# Configure remote
$remote = (& $gitExe remote get-url origin 2>$null | Out-String).Trim()
if ($LASTEXITCODE -eq 0 -and $remote) {
    if ($remote -ne $repo) {
        & $gitExe remote set-url origin $repo
    }
} else {
    & $gitExe remote add origin $repo
}

# Check oversized files
$large = Get-ChildItem $root -File -Recurse -Force |
    Where-Object {
        $_.FullName -notmatch '\\(\.git|node_modules|venv|\.venv)\\' -and
        $_.Length -gt 100MB
    }

if ($large) {
    $large | ForEach-Object {
        Write-Host "$($_.FullName) : $([math]::Round($_.Length / 1MB, 2)) MB"
    }
    throw "Files exceed GitHub's 100 MB limit. Configure Git LFS first."
}

# Fetch
Write-Host "`nFetching GitHub..."
& $gitExe fetch origin
if ($LASTEXITCODE -ne 0) { throw "Git fetch failed." }

# Create/switch branch
& $gitExe switch -C $branch
if ($LASTEXITCODE -ne 0) { throw "Branch creation failed." }

# Stage all files
Write-Host "`nStaging all files..."
& $gitExe add -A
if ($LASTEXITCODE -ne 0) { throw "Git add failed." }

# Commit
& $gitExe diff --cached --quiet
$diff = $LASTEXITCODE

if ($diff -eq 1) {
    & $gitExe commit -m "Integrate IITM Infrastructure Management and 3D Digital Twin"
    if ($LASTEXITCODE -ne 0) { throw "Commit failed." }
} elseif ($diff -ne 0) {
    throw "Unable to inspect staged changes."
} else {
    Write-Host "No new changes to commit."
}

# Confirm force push
Write-Host "`nTarget: $repo"
Write-Host "Branch: $branch"
Write-Host "Local folder: $root"

$confirm = Read-Host "Type PUSH to overwrite remote second branch"
if ($confirm -cne "PUSH") {
    Write-Host "Cancelled."
    exit
}

# Force push
& $gitExe push --force -u origin $branch
if ($LASTEXITCODE -ne 0) {
    throw "Push failed. Check authentication or GitHub branch protection."
}

Write-Host "`nPUSH SUCCESSFUL!" -ForegroundColor Green
Write-Host "https://github.com/Keerthi-Vasan07/IITM/tree/second"
