# Replay only the frozen local data; no data download or broker calls.
$ErrorActionPreference = "Stop"
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $env:LITELLM_LOCAL_MODEL_COST_MAP = "True"
    $env:DO_NOT_TRACK = "1"
    $env:OTEL_SDK_DISABLED = "true"
    $env:PREFECT_SERVER_ANALYTICS_ENABLED = "false"
    $env:OPENBLAS_NUM_THREADS = "1"
    $env:OMP_NUM_THREADS = "1"
    $env:PYTHONUTF8 = "1"
    $main = ".\.venv\Scripts\python.exe"
    $rd = ".\.test\rdlab\Scripts\python.exe"
    function Invoke-DiscoveryPython([string]$Exe,[string[]]$Arguments) {
        & $Exe -X utf8 -m @Arguments
        if ($LASTEXITCODE -ne 0) { throw "Failed: $Arguments" }
    }
    Invoke-DiscoveryPython $rd @("discovery.agent")
    Invoke-DiscoveryPython $main @("discovery.research")
    Invoke-DiscoveryPython $rd @("discovery.agent","--feedback")
    Invoke-DiscoveryPython $main @("discovery.holdout")
    Invoke-DiscoveryPython $main @("discovery.sensitivity")
    Invoke-DiscoveryPython $main @("unittest","discover","-s","tests","-p","test_discovery.py")
} finally {
    Pop-Location
}
