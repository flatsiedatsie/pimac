param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$BootDrive
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PyScript = Join-Path $ScriptDir "apply-dietpi-config.py"

python $PyScript $BootDrive
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
