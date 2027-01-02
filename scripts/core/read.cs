// The same work as `plain` in speed.py: every line of every log is taken apart. docs/architecture.md
using System.Diagnostics;
using System.Text.Json;

var files = Directory.GetFiles(args[0], "*.jsonl", SearchOption.AllDirectories);
double Middle(int times, Action does)
{
    var all = new List<double>();
    for (var i = 0; i < times; i++) { var clock = Stopwatch.StartNew(); does(); all.Add(clock.Elapsed.TotalMilliseconds); }
    all.Sort();
    return Math.Round(all[all.Count / 2], 1);
}
var lines = 0;
void Read(string file)
{
    foreach (var line in File.ReadLines(file)) { using var row = JsonDocument.Parse(line); Interlocked.Increment(ref lines); }
}
var stat = Middle(7, () => { foreach (var file in files) _ = new FileInfo(file).Length; });
var json = Middle(3, () => { foreach (var file in files) Read(file); });
var beside = Middle(3, () => Parallel.ForEach(files, Read));
Console.WriteLine(FormattableString.Invariant($"{{\"files\": {files.Length}, \"stat_ms\": {stat}, \"json_ms\": {json}, \"json_all_cores_ms\": {beside}}}"));
