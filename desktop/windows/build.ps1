$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new()
$source=if($env:STUDIO_SOURCE_ROOT){$env:STUDIO_SOURCE_ROOT}else{(Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path}
$root=if($env:STUDIO_BUILD_ROOT){$env:STUDIO_BUILD_ROOT}else{Join-Path $env:LOCALAPPDATA 'StudentAgeStudioBuild'}
$python=Join-Path $root 'venv\Scripts\python.exe'
$netfxName='NDP48-x86-x64-AllOS-ENU.exe'
$netfxSha256='0a3a390c47e639d0f7fc65b21195fee6b7f65b066f80f70c60fab191d14b7e40'
$netfxInstaller=if($env:STUDIO_NETFX_INSTALLER){[IO.Path]::GetFullPath($env:STUDIO_NETFX_INSTALLER)}else{Join-Path $root ('prerequisites-cache\'+$netfxName)}
function Assert-NetFxInstaller([string]$path){
 if((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $netfxSha256){throw '.NET offline installer SHA256 mismatch; refusing to bundle'}
 $signature=Get-AuthenticodeSignature -LiteralPath $path
 if($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate -or $signature.SignerCertificate.Subject -notmatch '(^|,\s*)CN=Microsoft Corporation(,|$)'){throw '.NET offline installer must have a valid Microsoft Corporation signature'}
}
if(Test-Path -LiteralPath $netfxInstaller -PathType Leaf){
 Assert-NetFxInstaller $netfxInstaller
}else{
 if($env:STUDIO_NETFX_INSTALLER){throw ('Configured .NET offline installer is missing: '+$netfxInstaller)}
 New-Item -ItemType Directory -Force ([IO.Path]::GetDirectoryName($netfxInstaller)) | Out-Null
 $netfxDownload=$netfxInstaller+'.download-'+[Guid]::NewGuid().ToString('N')+'.exe'
 try{
  Invoke-WebRequest -Uri 'https://go.microsoft.com/fwlink/?linkid=2088631' -OutFile $netfxDownload -UseBasicParsing
  Assert-NetFxInstaller $netfxDownload
  Move-Item -LiteralPath $netfxDownload -Destination $netfxInstaller
 }finally{if(Test-Path -LiteralPath $netfxDownload){Remove-Item -LiteralPath $netfxDownload -Force}}
}
if(-not $env:STUDIO_REUSE_BUILD_DEPS){
 & $python -m pip install --disable-pip-version-check imageio-ffmpeg numpy 'certifi>=2026.2.25'
 if($LASTEXITCODE -ne 0){throw 'ffmpeg failed'}
}
$stage=Join-Path $root 'source'
# Recreate staged data so deleted source files cannot leak into later packages.
if(Test-Path "$stage\standalone"){Remove-Item "$stage\standalone" -Recurse -Force}
New-Item -ItemType Directory -Force "$stage\standalone" | Out-Null
Get-ChildItem "$source\standalone" -File | Where-Object {$_.Extension -in '.py','.js','.json','.html','.css','.png','.svg'} | Copy-Item -Destination "$stage\standalone" -Force
if(Test-Path "$source\standalone\vendor-steamworks"){Copy-Item "$source\standalone\vendor-steamworks" "$stage\standalone\vendor-steamworks" -Recurse -Force}
if(Test-Path "$stage\standalone\ui-assets"){Remove-Item "$stage\standalone\ui-assets" -Recurse -Force}
Copy-Item "$source\standalone\ui-assets" "$stage\standalone\ui-assets" -Recurse -Force
Copy-Item "$source\desktop\windows\main.py" "$stage\main.py" -Force
Copy-Item "$source\desktop\windows\startup_diagnostics.py" "$stage\startup_diagnostics.py" -Force
Copy-Item "$source\desktop\windows\child_processes.py" "$stage\child_processes.py" -Force
Set-Location $stage
$out=Join-Path $root 'dist'
$cleanArgs=@();if(-not $env:STUDIO_INCREMENTAL_BUILD){$cleanArgs=@('--clean')}
# 先编译好引擎，省去每次启动重新编译。
& $python -m compileall -q --invalidation-mode unchecked-hash "$stage\standalone"
if($LASTEXITCODE){throw '编译引擎失败'}
& $python -m PyInstaller --noconfirm @cleanArgs --name StudioEngine --console --icon "$source\desktop\windows\studio.ico" --distpath $out --workpath "$root\work" --specpath $root --paths "$stage\standalone" --add-data "$stage\standalone;standalone" --add-data "$source\desktop\windows\studio.ico;icons" --add-data "$source\desktop\windows\studio-day.ico;icons" --collect-data certifi --collect-all webview --collect-all UnityPy --collect-data archspec --collect-all imageio_ffmpeg --hidden-import server --hidden-import platform_support --hidden-import game_locator --hidden-import PIL.Image --hidden-import numpy --exclude-module PyQt5 --exclude-module PySide6 "$stage\main.py"
if($LASTEXITCODE -ne 0){throw 'Freezing failed'}
$version=& $python -c "import sys;sys.path.insert(0,sys.argv[1]);from error_logs import APP_VERSION;print(APP_VERSION)" "$stage\standalone"
if($LASTEXITCODE -ne 0){throw 'Version read failed'}
$packageName=if($env:STUDIO_PACKAGE_NAME){$env:STUDIO_PACKAGE_NAME}else{'StudentAgeStudio-Windows-'+$version.Trim()}
$package=Join-Path $root $packageName
New-Item -ItemType Directory -Force $package | Out-Null
if(Test-Path "$package\runtime"){Remove-Item "$package\runtime" -Recurse -Force}
Move-Item "$out\StudioEngine" "$package\runtime"
New-Item -ItemType Directory -Force "$package\runtime\_internal\archspec\cpu" | Out-Null
$audioLib="$root\venv\Lib\site-packages\fmod_toolkit\libfmod\Windows\x64"
New-Item -ItemType Directory -Force "$package\runtime\_internal\fmod_toolkit\libfmod\Windows" | Out-Null
Copy-Item $audioLib "$package\runtime\_internal\fmod_toolkit\libfmod\Windows\x64" -Recurse -Force
$runtimeManifest=Join-Path $root 'runtime-sha256.txt'
Get-ChildItem "$package\runtime" -Recurse -File -Filter *.dll | Sort-Object FullName | ForEach-Object {
 $relative=$_.FullName.Substring($package.Length+1)
 ((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant())+'  '+$relative
} | Set-Content -LiteralPath $runtimeManifest -Encoding ASCII
# 启动器的文件版本与编辑器版本一致。
$launcherVersion=Join-Path $root 'LauncherVersion.cs'
'[assembly: System.Reflection.AssemblyVersion("{0}")][assembly: System.Reflection.AssemblyFileVersion("{0}")]' -f ([regex]::Match($version,'\d+\.\d+\.\d+').Value+'.0') | Set-Content -LiteralPath $launcherVersion -Encoding ASCII
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe "/win32icon:$source\desktop\windows\studio.ico" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll "/resource:$runtimeManifest,runtime-sha256.txt" "/out:$package\拾光工坊.exe" "$source\desktop\windows\Launcher.cs" $launcherVersion
if($LASTEXITCODE -ne 0){throw 'Launcher failed'}
& $python -m pip freeze | Out-File "$package\dependencies.txt" -Encoding utf8
Copy-Item "$source\desktop\windows\使用说明.txt" $package -Force
Copy-Item "$source\LICENSE" $package -Force
Copy-Item "$source\THIRD_PARTY_NOTICES.md" $package -Force
& $python "$source\tools\bundle_windows_netfx.py" --prepare-directory $package --installer $netfxInstaller --installer-sha256 $netfxSha256
if($LASTEXITCODE -ne 0){throw '.NET offline component bundling failed'}
Assert-NetFxInstaller (Join-Path $package ('prerequisites\'+$netfxName))
Write-Output ('PACKAGE='+$package)
