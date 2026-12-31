<#
.SYNOPSIS
    S6 采集与点击工具（参数化版，无用户路径硬编码）

.DESCRIPTION
    多虚拟屏架构下，App 运行在独立 display 上，默认屏截图会得到纯白图。
    本脚本自动解析目标 App 所在 displayId，并拒绝使用默认屏采集。

.PARAMETER Action
    status  | 查看设备、display 与目标 App 状态
    capture | 采集目标 display 截图
    dump    | 采集目标 display 的 UI 层级
    tap     | 在目标 display 上点击

.EXAMPLE
    $env:ANDROWS_ADB = 'C:\path\to\adb.exe'
    .\androws-capture.ps1 -DeviceId emulator-5554 -PackageName com.example.app -Action status

.EXAMPLE
    .\androws-capture.ps1 -Action capture -OutFile D:\out\shot.png
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('status', 'capture', 'dump', 'tap')]
    [string]$Action,

    [string]$AdbPath = $env:ANDROWS_ADB,
    [string]$DeviceId = $env:ANDROWS_DEVICE,
    [string]$PackageName = $env:ANDROWS_PACKAGE,
    [string]$OutDir = $env:ANDROWS_OUTDIR,
    [string]$OutFile,
    [int]$X = -1,
    [int]$Y = -1,
    [int]$DisplayId = -1
)

$ErrorActionPreference = 'Stop'

function Fail($msg) { Write-Error $msg; exit 1 }

if (-not $AdbPath) { Fail '缺少 -AdbPath 或环境变量 ANDROWS_ADB（adb 可执行文件路径）' }
if (-not (Test-Path $AdbPath)) { Fail "adb 不存在: $AdbPath" }

$adbArgs = @()
if ($DeviceId) { $adbArgs += @('-s', $DeviceId) }

function Invoke-Adb([string[]]$a) {
    $out = & $AdbPath @($adbArgs + $a) 2>&1
    return ($out -join "`n")
}

# ---- display 解析：找出承载目标 App 的 displayId ----
function Resolve-DisplayId {
    if ($DisplayId -ge 0) { return $DisplayId }

    $wantPkg = $PackageName
    if (-not $wantPkg) {
        Write-Warning '未指定 -PackageName，无法按包名定位 display；若设备仅一块屏幕可用 -DisplayId 显式指定'
        return -1
    }

    # 方法一：dumpsys display 中查找包名所在的 display 段
    $disp = Invoke-Adb @('shell', 'dumpsys', 'display')
    $curId = $null
    foreach ($line in ($disp -split "`n")) {
        if ($line -match 'mDisplayId[=\s]+(\d+)') { $curId = [int]$Matches[1] }
        if ($curId -ne $null -and $line -match [regex]::Escape($wantPkg)) { return $curId }
    }

    # 方法二：SurfaceFlinger 层信息，按包名找 display
    $sf = Invoke-Adb @('shell', 'dumpsys', 'SurfaceFlinger', '--display-id')
    foreach ($line in ($sf -split "`n")) {
        if ($line -match [regex]::Escape($wantPkg) -and $line -match '(\d+)') { return [int]$Matches[1] }
    }

    # 方法三：dumpsys window displays，统计有几块屏
    $win = Invoke-Adb @('shell', 'dumpsys', 'window', 'displays')
    $ids = [regex]::Matches($win, 'Display:\s*mDisplayId=(\d+)') | ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique
    if ($ids.Count -eq 1) { return [int]$ids[0] }
    if ($ids.Count -gt 1) {
        Write-Warning ("检测到多块 display: " + ($ids -join ', ') + '。请用 -DisplayId 显式指定，禁止采集默认屏。')
    }
    return -1
}

function Ensure-OutDir {
    if (-not $OutDir) { $script:OutDir = Join-Path ([IO.Path]::GetTempPath()) 'androws-capture' }
    if (-not (Test-Path $script:OutDir)) { New-Item -ItemType Directory -Path $script:OutDir -Force | Out-Null }
}

switch ($Action) {

    'status' {
        Write-Host '=== 设备 ==='
        Write-Host (Invoke-Adb @('devices', '-l'))

        Ensure-OutDir
        Write-Host "`n=== display 解析 ==="
        $id = Resolve-DisplayId
        if ($id -ge 0) {
            Write-Host "目标 App 「$PackageName」所在 displayId = $id"
        }
        else {
            Write-Host '未能解析出目标 displayId。可能原因：App 未运行、虚拟屏被回收。'
            Write-Host '处置：用桌面快捷方式重新拉起 App（例如 AndrowsLauncher.exe --from <n> --launch-pkg-name <pkg> --launch-proc-name Androws.exe）后重试。'
        }

        Write-Host "`n=== 目标 App ==="
        if ($PackageName) {
            $pid2 = (Invoke-Adb @('shell', 'pidof', $PackageName)).Trim()
            if ($pid2) { Write-Host "$PackageName 运行中 pid=$pid2" } else { Write-Host "$PackageName 未运行" }
        }
    }

    'capture' {
        $id = Resolve-DisplayId
        if ($id -lt 0) { Fail '未解析出 displayId，拒绝使用默认屏采集（会得到纯白图）。请用 -DisplayId 指定或先 -Action status 排查。' }

        Ensure-OutDir
        if (-not $OutFile) {
            $OutFile = Join-Path $OutDir ("capture_{0}_{1}.png" -f $id, (Get-Date -Format 'yyyyMMdd_HHmmss'))
        }
        $remote = '/sdcard/_cap_tmp.png'
        Invoke-Adb @('shell', 'screencap', '-d', "$id", '-p', $remote) | Out-Null
        Invoke-Adb @('pull', $remote, $OutFile) | Out-Null
        Invoke-Adb @('shell', 'rm', '-f', $remote) | Out-Null

        if ((Test-Path $OutFile) -and (Get-Item $OutFile).Length -gt 0) {
            Write-Host "已采集 display $id -> $OutFile ($((Get-Item $OutFile).Length) 字节)"
        }
        else { Fail '采集失败或文件为 0 字节' }
    }

    'dump' {
        $id = Resolve-DisplayId
        if ($id -lt 0) { Fail '未解析出 displayId，拒绝 dump 默认屏。' }

        Ensure-OutDir
        if (-not $OutFile) {
            $OutFile = Join-Path $OutDir ("ui_{0}_{1}.xml" -f $id, (Get-Date -Format 'yyyyMMdd_HHmmss'))
        }
        $remote = '/sdcard/_ui_tmp.xml'
        Invoke-Adb @('shell', 'uiautomator', 'dump', '--display', "$id", $remote) | Out-Null
        Invoke-Adb @('pull', $remote, $OutFile) | Out-Null
        Invoke-Adb @('shell', 'rm', '-f', $remote) | Out-Null
        Write-Host "已 dump display $id -> $OutFile"
    }

    'tap' {
        if ($X -lt 0 -or $Y -lt 0) { Fail 'tap 需要 -X 与 -Y（目标 display 内坐标）' }
        $id = Resolve-DisplayId
        if ($id -lt 0) { Fail '未解析出 displayId，拒绝在默认屏点击。' }
        Invoke-Adb @('shell', 'input', '-d', "$id", 'tap', "$X", "$Y") | Out-Null
        Write-Host "已点击 display $id ($X, $Y)"
    }
}
