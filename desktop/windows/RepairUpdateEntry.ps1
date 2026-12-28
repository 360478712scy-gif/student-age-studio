param(
    [string]$LocationsFile,
    [string]$UpdatesRoot,
    [switch]$Interactive
)

# Only move the known update-panel mount after its settings body is attached.
# Run after closing StudentAge Studio. Never change update state or user data.
# -Interactive: started by the .cmd file, which keeps the window open afterwards. All words are here: a batch file cannot
# hold Chinese that every console reads.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Finish([int]$Code) {
    if ($Interactive) { Write-Host '按任意键关闭。' }
    exit $Code
}

# What Windows said goes into the folder of the launcher's logs.
function SaveLog([string]$Text) {
    try {
        $folder = Join-Path $env:LOCALAPPDATA 'StudentAgeStudio\Diagnostics'
        [void][IO.Directory]::CreateDirectory($folder)
        $file = Join-Path $folder ('repair-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N') + '.log')
        [IO.File]::WriteAllText($file, $Text, (New-Object Text.UTF8Encoding($false)))
        return $file
    } catch { return '' }
}

function LineCount([string]$Text, [string]$Line) {
    return [regex]::Matches($Text, '(?m)^' + [regex]::Escape($Line) + '\r?$').Count
}

function HashBytes([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function CheckPlainPath([string]$Path, [string]$Boundary) {
    $current = $Path
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw '更新文件夹包含链接或重定向路径，无法修复。未修改任何文件。'
            }
        }
        if ($current.TrimEnd('\') -eq $Boundary.TrimEnd('\')) { break }
        $parent = [IO.Path]::GetDirectoryName($current)
        if ($parent -eq $current) { break }
        $current = $parent
    }
}

if ($Interactive) {
    Write-Host '修复更新入口。请先完全退出拾光工坊。'
    [void](Read-Host '按 Enter 键开始')
}
try {
    if (-not $LocationsFile) {
        if (-not $UpdatesRoot) {
            if (-not $env:LOCALAPPDATA) { throw '未找到应用数据文件夹。未修改任何文件。' }
            $UpdatesRoot = Join-Path $env:LOCALAPPDATA 'StudentAgeStudio\Updates'
        }
        if (-not [IO.Path]::IsPathRooted($UpdatesRoot)) { throw '参数 UpdatesRoot 须为完整路径。' }
        $UpdatesRoot = [IO.Path]::GetFullPath($UpdatesRoot)
        $stateFile = Join-Path $UpdatesRoot 'active.json'
        if (Test-Path -LiteralPath $stateFile -PathType Leaf) {
            CheckPlainPath $stateFile $UpdatesRoot
            $state = [IO.File]::ReadAllText($stateFile, [Text.Encoding]::UTF8) | ConvertFrom-Json
            if ($state -isnot [pscustomobject]) { throw '无法识别更新记录 active.json。未修改任何文件。' }
            $activeProperty = $state.PSObject.Properties['active']
            $identifier = if ($null -eq $activeProperty) { $null } else { $activeProperty.Value }
            if ($null -ne $identifier -and $identifier -ne '') {
                if ($identifier -isnot [string] -or -not [regex]::IsMatch($identifier, '\A[A-Za-z0-9][A-Za-z0-9._-]{0,100}\z')) {
                    throw '更新记录中的版本标识无效。未修改任何文件。'
                }
                $versions = [IO.Path]::GetFullPath((Join-Path $UpdatesRoot 'versions'))
                $candidate = [IO.Path]::GetFullPath((Join-Path $versions ($identifier + '\standalone\locations.js')))
                if (-not $candidate.StartsWith($versions.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
                    throw '更新路径超出版本文件夹。未修改任何文件。'
                }
                CheckPlainPath $candidate $UpdatesRoot
                if (Test-Path -LiteralPath $candidate -PathType Leaf) { $LocationsFile = $candidate }
            }
        }
        if (-not $LocationsFile) {
            Add-Type -AssemblyName System.Windows.Forms
            $picker = New-Object System.Windows.Forms.OpenFileDialog
            try {
                $picker.Title = '选择编辑器 standalone 文件夹中的 locations.js'
                $picker.Filter = 'locations.js|locations.js'
                $picker.CheckFileExists = $true
                if ($picker.ShowDialog() -ne [Windows.Forms.DialogResult]::OK) {
                    Write-Host '已取消。未修改任何文件。'
                    Finish 2
                }
                $LocationsFile = $picker.FileName
            } finally { $picker.Dispose() }
        }
    }
    if (-not [IO.Path]::IsPathRooted($LocationsFile)) { throw '参数 LocationsFile 须为完整路径。' }
    $LocationsFile = [IO.Path]::GetFullPath($LocationsFile)
    if ([IO.Path]::GetFileName($LocationsFile) -ine 'locations.js' -or -not (Test-Path -LiteralPath $LocationsFile -PathType Leaf)) {
        throw '所选文件不是 locations.js，或文件不存在。未修改任何文件。'
    }
    CheckPlainPath $LocationsFile ([IO.Path]::GetDirectoryName($LocationsFile))
    $original = [IO.File]::ReadAllBytes($LocationsFile)
    $encoding = New-Object Text.UTF8Encoding($false, $true)
    $text = $encoding.GetString($original)
    $beforeHash = HashBytes $original
    $oldMount = "    const update=document.createElement('section');update.className='location-section';update.dataset.settingsGroup='about';body.prepend(update);window.STUDIO_UPDATES?.mount(update);"
    $newMount = "    const update=document.createElement('section');update.className='location-section';update.dataset.settingsGroup='about';body.prepend(update);"
    $oldAppend = '    dialog.append(nav,body);selectTab();'
    $newAppend = '    dialog.append(nav,body);selectTab();window.STUDIO_UPDATES?.mount(update);'
    $mountCount = [regex]::Matches($text, [regex]::Escape('window.STUDIO_UPDATES?.mount(update);')).Count
    if ($mountCount -eq 1 -and (LineCount $text $newMount) -eq 1 -and (LineCount $text $newAppend) -eq 1) {
        Write-Host '更新入口已经修复过。未修改任何文件。'
        if (-not $Interactive) { @{status='already_fixed';target=$LocationsFile;beforeSha256=$beforeHash;afterSha256=$beforeHash} | ConvertTo-Json -Compress }
        Finish 0
    }
    if ($mountCount -ne 1 -or (LineCount $text $oldMount) -ne 1 -or (LineCount $text $oldAppend) -ne 1) {
        throw '文件内容与已知的更新入口问题不符。未修改任何文件。'
    }
    $patched = $text.Replace($oldMount, $newMount).Replace($oldAppend, $newAppend)
    $result = $encoding.GetBytes($patched)
    $afterHash = HashBytes $result
    $suffix = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N')
    $backup = $LocationsFile + '.update-entry-' + $suffix + '.bak'
    $temporary = $LocationsFile + '.update-entry-' + $suffix + '.tmp'
    [IO.File]::WriteAllBytes($backup, $original)
    if ((HashBytes ([IO.File]::ReadAllBytes($backup))) -ne $beforeHash) { throw '备份校验未通过，已停止修复。' }
    [IO.File]::WriteAllBytes($temporary, $result)
    if ((HashBytes ([IO.File]::ReadAllBytes($LocationsFile))) -ne $beforeHash) { throw '修复期间文件被其他程序修改，已停止修复。备份已保留。' }
    [IO.File]::Replace($temporary, $LocationsFile, $backup)
    if ((HashBytes ([IO.File]::ReadAllBytes($backup))) -ne $beforeHash) { throw '备份的最终校验未通过。备份已保留。' }
    if ((HashBytes ([IO.File]::ReadAllBytes($LocationsFile))) -ne $afterHash) { throw '修复后的文件校验未通过。备份已保留。' }
    Write-Host '更新入口已修复。重新打开拾光工坊，在“工坊设置 › 版本与反馈”中检查更新。'
    Write-Host ('原文件备份：' + $backup)
    if (-not $Interactive) { @{status='fixed';target=$LocationsFile;backup=$backup;beforeSha256=$beforeHash;afterSha256=$afterHash} | ConvertTo-Json -Compress }
    Finish 0
} catch {
    # The messages above are the script's own. Anything else speaks English or the language of Windows and is told by its cause.
    $fault = $_.Exception
    if ($_.TargetObject -is [string] -and $_.TargetObject -eq $fault.Message) {
        Write-Host $fault.Message -ForegroundColor Red
    } else {
        $log = SaveLog ($fault.ToString() + "`r`n" + $_.ScriptStackTrace)
        while ($fault.InnerException) { $fault = $fault.InnerException }
        $why = '原因未能识别'
        if ($fault -is [UnauthorizedAccessException]) { $why = '没有访问权限' }
        elseif ($fault -is [IO.FileNotFoundException] -or $fault -is [IO.DirectoryNotFoundException]) { $why = '文件或文件夹不存在' }
        elseif ($fault -is [IO.IOException]) { $why = '文件正被其他程序占用，或磁盘无法写入' }
        elseif ($fault -is [Text.DecoderFallbackException]) { $why = '文字编码不是 UTF-8' }
        elseif ($fault -is [ArgumentException]) { $why = '更新记录已损坏' }
        Write-Host ('修复未能完成：' + $why + '。') -ForegroundColor Red
        if ($log) { Write-Host ('详细日志：' + $log) }
    }
    Finish 1
}
