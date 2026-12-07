# Icon Rescue selftest —— 一条命令跑完所有能自动验的检查
# 用法：  powershell -NoProfile -ExecutionPolicy Bypass -File selftest.ps1
#        加 -WithCache 会真的重建图标缓存（会重启资源管理器，屏幕闪一下）
param([switch]$WithCache)

$root = $PSScriptRoot
$bat = Join-Path $root 'icon-fix.bat'
$results = New-Object System.Collections.Generic.List[object]
$tmp = Join-Path $env:TEMP ('iconrescue_selftest_' + [guid]::NewGuid().ToString('N').Substring(0, 8))

function Add-Result($name, $ok, $detail) {
    $results.Add([pscustomobject]@{ Name = $name; Ok = $ok; Detail = $detail })
    if ($ok) {
        Write-Host ("[PASS] " + $name) -ForegroundColor Green
    } else {
        Write-Host ("[FAIL] " + $name) -ForegroundColor Red
    }
    if ($detail) { Write-Host ("       " + $detail) -ForegroundColor DarkGray }
}

function Run-Bat([string]$file, [string]$argStr) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "$env:SystemRoot\System32\cmd.exe"
    $psi.Arguments = if ($argStr) { '/c ""' + $file + '" ' + $argStr + '"' } else { '/c ""' + $file + '""' }
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.RedirectStandardInput = $true
    $psi.CreateNoWindow = $true
    $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
    $p = [System.Diagnostics.Process]::Start($psi)
    $p.StandardInput.Close()
    $o = $p.StandardOutput.ReadToEnd()
    $e = $p.StandardError.ReadToEnd()
    $p.WaitForExit()
    return [pscustomobject]@{ Code = $p.ExitCode; Out = $o; Err = $e }
}

Write-Host ""
Write-Host "===== Icon Rescue selftest =====" -ForegroundColor Cyan
Write-Host ""

# ---------- 1. bat 文件本身：纯 ASCII + CRLF ----------
$bats = Get-ChildItem -LiteralPath $root -Filter *.bat
$badBat = @()
foreach ($b in $bats) {
    $bytes = [IO.File]::ReadAllBytes($b.FullName)
    $nonAscii = ($bytes | Where-Object { $_ -gt 127 }).Count
    $bareLF = 0
    for ($i = 0; $i -lt $bytes.Length; $i++) {
        if ($bytes[$i] -eq 10 -and ($i -eq 0 -or $bytes[$i - 1] -ne 13)) { $bareLF++ }
    }
    if ($nonAscii -gt 0 -or $bareLF -gt 0) { $badBat += "$($b.Name)(ascii=$nonAscii,lf=$bareLF)" }
}
Add-Result "bat 编码/行尾 ($($bats.Count) 个)" ($badBat.Count -eq 0) ($(if ($badBat) { $badBat -join ', ' } else { "全部纯 ASCII + CRLF" }))

# ---------- 2. -selftest，顺便问出它用的是哪个 Python ----------
$r = Run-Bat $bat '-selftest'
$ok = ($r.Code -eq 0 -and $r.Out -match 'python\s*:')
Add-Result "-selftest 正常退出" $ok "exit=$($r.Code)"
$pyLine = ([regex]::Match($r.Out, '(?m)^\s*python\s*:\s*(.+?)\s*$')).Groups[1].Value.Trim('"')
$pyExe = $null; $pyArgs = @()
if ($pyLine) {
    $parts = $pyLine.Split(' ', 2)
    $pyExe = $parts[0]
    if ($parts.Count -gt 1) { $pyArgs = $parts[1].Split(' ') }
}

# ---------- 3. Python 模块能编译 ----------
$pyFiles = Get-ChildItem -LiteralPath $root -Filter *.py | ForEach-Object { $_.FullName }
if ($pyExe) {
    & $pyExe @pyArgs -m py_compile @pyFiles 2>&1 | Out-Null
    Add-Result "py_compile ($($pyFiles.Count) 个模块)" ($LASTEXITCODE -eq 0) "python=$pyLine, exit=$LASTEXITCODE"
} else {
    Add-Result "py_compile ($($pyFiles.Count) 个模块)" $false "入口脚本没报告 Python 路径"
}

# ---------- 4. 恶劣路径（空格 & ! 括号 中文）----------
$weird = Join-Path $tmp '图标 工具 (测试)&x!y'
New-Item -ItemType Directory -Path $weird -Force | Out-Null
Get-ChildItem -LiteralPath $root -File | Where-Object { $_.Extension -in '.py', '.bat', '.txt' } |
    ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $weird -Force }
$wbat = Join-Path $weird 'icon-fix.bat'
$r = Run-Bat $wbat '-selftest'
$ok = ($r.Code -eq 0 -and $r.Out -match 'selftest')
Add-Result "恶劣路径下能跑" $ok "路径含 空格 & ! 括号 中文  exit=$($r.Code)"

# ---------- 5. 拖入非快捷方式要跳过 ----------
$r = Run-Bat $bat 'C:\Windows\notepad.exe --check'
$ok = ($r.Out -match 'skipped' -and $r.Code -eq 0)
Add-Result "非 .lnk 参数被跳过" $ok "exit=$($r.Code)"

# ---------- 6. 脚本缺失 -> 非 0 退出 + 错误提示 ----------
$t = [IO.File]::ReadAllText($bat)
$broken = Join-Path $tmp 'broken.bat'
[IO.File]::WriteAllText($broken, $t.Replace('icon_fix.py', 'nosuch_script.py'), (New-Object Text.UTF8Encoding($false)))
$r = Run-Bat $broken '--check'
$ok = ($r.Code -ne 0 -and $r.Out -match 'ERROR')
Add-Result "脚本缺失时报错" $ok "exit=$($r.Code)"

# ---------- 7. 完全找不到 Python -> exit 1 ----------
$nopy = Join-Path $tmp 'nopy.bat'
$tn = $t.Replace('"py -3"', '"py_nope -3"').Replace('"python"', '"python_nope"')
$tn = $tn.Replace('"%LOCALAPPDATA%\Programs\Python\Python313\python.exe"', '"X:\nope\a13.exe"')
$tn = $tn.Replace('"%LOCALAPPDATA%\Programs\Python\Python312\python.exe"', '"X:\nope\a12.exe"')
$tn = $tn.Replace('"%LOCALAPPDATA%\Programs\Python\Python311\python.exe"', '"X:\nope\a11.exe"')
$tn = $tn.Replace('"%LOCALAPPDATA%\Programs\Python\Python310\python.exe"', '"X:\nope\a10.exe"')
$tn = $tn.Replace('"C:\Python313\python.exe"', '"X:\nope\b13.exe"')
$tn = $tn.Replace('"C:\Python312\python.exe"', '"X:\nope\b12.exe"')
$tn = $tn.Replace('"C:\Python311\python.exe"', '"X:\nope\b11.exe"')
[IO.File]::WriteAllText($nopy, $tn, (New-Object Text.UTF8Encoding($false)))
$r = Run-Bat $nopy ''
$ok = ($r.Code -eq 1 -and $r.Out -match 'No usable Python')
Add-Result "无 Python 时明确报错" $ok "exit=$($r.Code)"

# ---------- 8. --check 只看不改 ----------
$icoDir = Join-Path $env:LOCALAPPDATA 'Icons'
$icoBefore = @(Get-ChildItem -LiteralPath $icoDir -ErrorAction SilentlyContinue | Select-Object -Expand Name)
$r = Run-Bat $bat '--check'
$icoAfter = @(Get-ChildItem -LiteralPath $icoDir -ErrorAction SilentlyContinue | Select-Object -Expand Name)
$ok = ($r.Code -eq 0 -and $r.Out -match '只看不改' -and $icoAfter.Count -eq $icoBefore.Count)
Add-Result "--check 只看不改" $ok "exit=$($r.Code), Icons 数量 $($icoBefore.Count) -> $($icoAfter.Count)"

# ---------- 9. 钉图标端到端 ----------
$sh = New-Object -ComObject WScript.Shell
$desk = [Environment]::GetFolderPath('Desktop')
$sample = Get-ChildItem -LiteralPath $desk -Filter *.lnk -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $sh.CreateShortcut($_.FullName).TargetPath -like '*.exe' } | Select-Object -First 1
if ($sample) {
    $tlnk = Join-Path $tmp 'pin_check.lnk'
    Copy-Item -LiteralPath $sample.FullName -Destination $tlnk -Force
    $before = $sh.CreateShortcut($tlnk).IconLocation
    $r = Run-Bat $bat ('"' + $tlnk + '"')
    $after = $sh.CreateShortcut($tlnk).IconLocation
    $ok = ($r.Code -eq 0 -and $after -like '*.ico*' -and $after -ne $before)
    Add-Result "钉图标端到端" $ok "$($sample.BaseName): [$before] -> [$after]"
    foreach ($f in (Get-ChildItem -LiteralPath $icoDir -ErrorAction SilentlyContinue)) {
        if ($icoBefore -notcontains $f.Name) { Remove-Item -LiteralPath $f.FullName -Force -ErrorAction SilentlyContinue }
    }
} else {
    Add-Result "钉图标端到端" $false "桌面上找不到带 exe 目标的快捷方式"
}

# ---------- 10. 可选：重建缓存 ----------
if ($WithCache) {
    $r = Run-Bat $bat ''
    $ok = ($r.Code -eq 0 -and $r.Out -match '完成：重建')
    Add-Result "重建图标缓存（会重启 explorer）" $ok "exit=$($r.Code)"
} else {
    Write-Host "[SKIP] 重建图标缓存（加 -WithCache 才测，会关掉你开着的资源管理器窗口）" -ForegroundColor Yellow
}

# ---------- 汇总 ----------
Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
$fail = @($results | Where-Object { -not $_.Ok })
Write-Host ""
if ($fail.Count -eq 0) {
    Write-Host ("全部通过（" + $results.Count + " 项）") -ForegroundColor Green
    exit 0
} else {
    Write-Host ("失败 " + $fail.Count + " 项：" + (($fail | ForEach-Object { $_.Name }) -join ', ')) -ForegroundColor Red
    exit 1
}
