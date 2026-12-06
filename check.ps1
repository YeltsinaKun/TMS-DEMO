$ErrorActionPreference = "Stop"

$python = ".\.venv\Scripts\python.exe"
$ruff = ".\.venv\Scripts\ruff.exe"
$environmentNames = @("DJANGO_DEBUG", "DJANGO_SECRET_KEY", "DJANGO_SKIP_DOTENV")
$previousEnvironment = @{}
foreach ($name in $environmentNames) {
    $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Invoke-CheckedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    Write-Host "`n> $Executable $($Arguments -join ' ')" -ForegroundColor Cyan
    & $Executable @Arguments
    $nativeExitCode = $LASTEXITCODE
    if ($nativeExitCode -ne 0) {
        Write-Host "CHECK FAILED: command exited with code ${nativeExitCode}: $Executable $($Arguments -join ' ')" -ForegroundColor Red
        exit $nativeExitCode
    }
}

$failureCode = 0
try {
    # Keep app checks and tests independent from a developer's .env deployment values.
    $env:DJANGO_DEBUG = "1"
    $env:DJANGO_SKIP_DOTENV = "1"

    Invoke-CheckedCommand $ruff @("check", ".")
    Invoke-CheckedCommand $ruff @("format", "--check", ".")
    Invoke-CheckedCommand $python @("manage.py", "check")
    Invoke-CheckedCommand $python @("manage.py", "makemigrations", "--check", "--dry-run")
    Invoke-CheckedCommand $python @("manage.py", "test")

    # A fake CI key is only for Django's deploy checks; it is not a real secret.
    $env:DJANGO_DEBUG = "0"
    $env:DJANGO_SECRET_KEY = "ci-fake-only-for-tests-8xK2-vP7-qR4-mN9-tZ6-dW3-hJ5"
    Invoke-CheckedCommand $python @("manage.py", "check", "--deploy")
}
catch {
    Write-Host "CHECK FAILED: $($_.Exception.Message)" -ForegroundColor Red
    $failureCode = 1
}
finally {
    foreach ($name in $environmentNames) {
        $value = $previousEnvironment[$name]
        if ($null -eq $value) {
            Remove-Item "Env:$name" -ErrorAction SilentlyContinue
        }
        else {
            Set-Item "Env:$name" $value
        }
    }
}

if ($failureCode -ne 0) {
    exit $failureCode
}

Write-Host "All checks passed." -ForegroundColor Green
