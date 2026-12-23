# Installs Naga on Windows:
#   irm https://raw.githubusercontent.com/PyMite6941/Naga/main/install.ps1 | iex
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'  # the progress bar makes downloads slow
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $kind = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'amd64' }
    $name = "naga-windows-$kind.exe"
    $from = if ($env:NAGA_DOWNLOAD) { $env:NAGA_DOWNLOAD } else { 'https://github.com/PyMite6941/Naga/releases/latest/download' }
    $folder = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid())
    New-Item -ItemType Directory $folder | Out-Null
    try {
        Write-Host 'downloading Naga...'
        $file = Join-Path $folder 'naga.exe'
        Invoke-WebRequest "$from/$name" -OutFile $file -UseBasicParsing
        Invoke-WebRequest "$from/checksums.txt" -OutFile "$folder\checksums.txt" -UseBasicParsing
        # Makes sure the download is whole
        $wanted = (Get-Content "$folder\checksums.txt" | Where-Object { $_ -like "*  $name" }) -split ' ' | Select-Object -First 1
        if (-not $wanted -or (Get-FileHash $file -Algorithm SHA256).Hash -ne $wanted) { throw 'the download is damaged. Try again' }
        & $file setup
        if ($LASTEXITCODE) { throw 'naga setup did not work' }
    } finally {
        Remove-Item $folder -Recurse -Force
    }
}
