# A tiny board for the tests: says its port, answers from the file state.json, ends when its input is closed.
param([string]$Folder, [string]$Do = '')
$ErrorActionPreference = 'Stop'
# Add-Content would lock the file from the test that reads it.
$starts = [IO.File]::Open((Join-Path $Folder 'starts.txt'), 'Append', 'Write', 'ReadWrite')
$line = [Text.Encoding]::ASCII.GetBytes("$PID`n")
$starts.Write($line, 0, $line.Length)
$starts.Close()
if ($Do -eq 'fall') { [Console]::Error.WriteLine('cannot start'); exit 3 }
$stdin = [Console]::OpenStandardInput()
$closed = $stdin.ReadAsync((New-Object byte[] 16), 0, 16)
if ($Do -eq 'silent') { $closed.Wait(); exit 0 }
$listener = New-Object Net.Sockets.TcpListener ([Net.IPAddress]::Loopback, 0)
$listener.Start()
[Console]::Out.WriteLine('{"port":' + $listener.LocalEndpoint.Port + '}')
while (!$closed.IsCompleted) {
    if (!$listener.Pending()) { Start-Sleep -Milliseconds 10; continue }
    $client = $listener.AcceptTcpClient()
    try {
        $stream = $client.GetStream()
        $reader = New-Object IO.StreamReader $stream
        $first = $reader.ReadLine()
        if ($first -notlike '*api/state*') { [IO.File]::AppendAllText((Join-Path $Folder 'asked.txt'), "$first`n") }
        while ($reader.ReadLine()) { }
        $body = [IO.File]::ReadAllBytes((Join-Path $Folder 'state.json'))
        $head = [Text.Encoding]::ASCII.GetBytes("HTTP/1.1 200 OK`r`nContent-Length: $($body.Length)`r`nConnection: close`r`n`r`n")
        $stream.Write($head, 0, $head.Length)
        $stream.Write($body, 0, $body.Length)
    } catch { } finally { $client.Close() }
}
# Not Add-Content: it loads its module first, and the board has three seconds to end.
[IO.File]::WriteAllText((Join-Path $Folder 'ends.txt'), "$PID")
