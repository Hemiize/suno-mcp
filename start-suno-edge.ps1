# Opens a separate Edge profile for Suno that the suno MCP server can attach to (127.0.0.1:9222).
# Sign in to suno.com yourself in this window; your normal Edge profile is not touched.
$edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$profileDir = Join-Path $PSScriptRoot 'edge-profile'
Start-Process $edge -ArgumentList @(
    '--remote-debugging-port=9222',
    '--remote-debugging-address=127.0.0.1',
    "--user-data-dir=$profileDir",
    '--no-first-run',
    'https://suno.com/create'
)
