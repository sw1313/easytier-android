param(
    [ValidateSet('stable', 'nightly', 'custom')][string]$Channel = 'custom',
    [ValidateSet('aarch64', 'armv7', 'x86_64')][string]$Architecture = 'aarch64',
    [string]$UpstreamRef = ''
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/core-source.ps1"
$source = if ($Channel -eq 'stable') { 'core' } else { "$Channel/core" }
$commit = Set-CoreSource $source $UpstreamRef
$env:EASYTIER_UPSTREAM_COMMIT = $commit
if ($Channel -eq 'nightly') {
    if ($env:NIGHTLY_RUST_TOOLCHAIN) {
        if ($env:NIGHTLY_RUST_TOOLCHAIN -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid Nightly Rust version' }
        $env:RUSTUP_TOOLCHAIN = $env:NIGHTLY_RUST_TOOLCHAIN
    }
    Push-Location nightly
    try {
        $rustc = & "$env:USERPROFILE/.cargo/bin/rustc.exe" --version
        if ($LASTEXITCODE -or $rustc -notmatch '^rustc (\d+\.\d+\.\d+) ') { throw 'Cannot identify stable Nightly compiler' }
        $rustVersion = $Matches[1]
        if ($env:NIGHTLY_RUST_TOOLCHAIN -and $rustVersion -ne $env:NIGHTLY_RUST_TOOLCHAIN) { throw 'Nightly compiler mismatch' }
    } finally { Pop-Location }
}
& ./build-native.ps1 -Channel $Channel -Architecture $Architecture
if ($env:NIGHTLY_LOCK_SHA256 -and $Channel -eq 'nightly') {
    if ((Get-FileHash 'nightly/Cargo.lock' -Algorithm SHA256).Hash -ne $env:NIGHTLY_LOCK_SHA256) {
        throw 'Nightly build changed the prepared dependency lock'
    }
}
$abi = @{ aarch64 = 'arm64-v8a'; armv7 = 'armeabi-v7a'; x86_64 = 'x86_64' }[$Architecture]
$library = if ($Channel -eq 'stable') { "app/src/main/jniLibs/$abi/libeasytier_mobile.so" } else { "dist/$Channel-libs/$abi/libeasytier_mobile.so" }
$tools = "$env:ANDROID_HOME/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin"
$exports = & "$tools/llvm-nm.exe" --dynamic --defined-only $library
if ($LASTEXITCODE -or !($exports -match 'Java_com_hfzy_easytier_NativeCore_call')) {
    throw 'JNI entry point is missing'
}
$destination = "ci-artifacts/$Channel/$Architecture"
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Copy-Item -LiteralPath $library -Destination "$destination/libeasytier_mobile.so"
$workspace = if ($Channel -eq 'stable') { '.' } else { $Channel }
Copy-Item -LiteralPath "$workspace/Cargo.lock" -Destination "$destination/Cargo.lock"
& "$tools/llvm-readelf.exe" --file-header --program-headers $library > "$destination/elf.txt"
if ($LASTEXITCODE) { throw 'ELF inspection failed' }
[ordered]@{
    api = 1
    adapterBuild = switch ($Channel) { custom { 6 } nightly { 5 } stable { if ($env:EASYTIER_ADAPTER_BUILD) { [int]$env:EASYTIER_ADAPTER_BUILD } else { 4 } } }
    channel = $Channel
    abi = $abi
    upstreamCommit = $commit
    rustToolchain = if ($Channel -eq 'nightly') { $rustVersion } else { '1.95.0' }
    adapterCommit = (& git rev-parse HEAD).Trim()
    lockSha256 = (Get-FileHash -LiteralPath "$workspace/Cargo.lock" -Algorithm SHA256).Hash.ToLowerInvariant()
    sha256 = (Get-FileHash -LiteralPath $library -Algorithm SHA256).Hash.ToLowerInvariant()
} | ConvertTo-Json | Set-Content -LiteralPath "$destination/build-info.json" -Encoding utf8
