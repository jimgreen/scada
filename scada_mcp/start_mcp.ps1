# 启动南极秦岭站 SCADA MCP 服务（默认 Streamable HTTP 模式 + 后台脱离运行，传 -Foreground 或 --foreground 时留前台）
param(
    [string]$Python = "",
    [string]$BindHost = "",
    [int]$Port = 0,
    [string]$WorkspaceRoot = "",
    [string]$RuntimeName = "",
    [string]$SceneName = "",
    [switch]$ReadOnly,
    [switch]$AllowControl,
    [switch]$DirectOnly,
    [switch]$Foreground,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

$PythonExe = $Python
if (-not $PythonExe) {
    $PythonExe = $env:SCADA_PYTHON
}
if (-not $PythonExe -or -not (Test-Path $PythonExe)) {
    $VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $VenvPy) {
        $PythonExe = $VenvPy
    } else {
        $PythonExe = "python"
    }
}

$HasFg = $Foreground.IsPresent
$HasTransport = $false
if ($ExtraArgs) {
    for ($i = 0; $i -lt $ExtraArgs.Count; $i++) {
        $arg = $ExtraArgs[$i]
        if ($arg -ieq "--foreground") {
            $HasFg = $true
        }
        if ($arg -ieq "--transport" -or $arg -ilike "--transport=*") {
            $HasTransport = $true
        }
    }
}

$CmdArgs = @("-B", "-m", "scada_mcp")
if (-not $HasTransport) {
    $CmdArgs += @("--transport", "http")
}
if ($BindHost) {
    $CmdArgs += @("--host", $BindHost)
}
if ($Port -gt 0) {
    $CmdArgs += @("--port", "$Port")
}
if ($WorkspaceRoot) {
    $CmdArgs += @("--workspace-root", $WorkspaceRoot)
}
if ($RuntimeName) {
    $CmdArgs += @("--runtime-name", $RuntimeName)
}
if ($SceneName) {
    $CmdArgs += @("--scene-name", $SceneName)
}
if ($ReadOnly.IsPresent) {
    $CmdArgs += "--read-only"
}
if ($AllowControl.IsPresent) {
    $CmdArgs += "--allow-control"
}
if ($DirectOnly.IsPresent) {
    $CmdArgs += "--direct-only"
}

# 仅在非 stdio 模式下追加 --daemon；stdio 传输严禁转后台
$IsStdio = $false
if ($ExtraArgs) {
    for ($i = 0; $i -lt $ExtraArgs.Count; $i++) {
        if ($ExtraArgs[$i] -ieq "--transport" -and ($i + 1) -lt $ExtraArgs.Count -and $ExtraArgs[$i + 1] -ieq "stdio") {
            $IsStdio = $true
            break
        }
        if ($ExtraArgs[$i] -ieq "--transport=stdio") {
            $IsStdio = $true
            break
        }
    }
}

if (-not $IsStdio) {
    if ($HasFg) {
        $CmdArgs += "--foreground"
    } else {
        $CmdArgs += "--daemon"
    }
}

if ($ExtraArgs) {
    foreach ($arg in $ExtraArgs) {
        if ($arg -ine "--foreground" -and $arg -ine "--daemon" -and $arg -ine "--background") {
            $CmdArgs += $arg
        }
    }
}

& $PythonExe @CmdArgs
exit $LASTEXITCODE
