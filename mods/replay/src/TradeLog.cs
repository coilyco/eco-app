using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Threading.Channels;

namespace EcoReplay;

// One priced sale per line for the item page's every-sale list (COI-5841, format from eco-app PR 140).
// Only item, unit price and quantity leave the server: no player, store, owner or currency.
public static class TradeLine
{
    public const int Version = 1;

    public static string? Format(long unixSeconds, string? item, double currencyAmount, double quantity)
    {
        if (string.IsNullOrEmpty(item) || !(quantity > 0) || double.IsNaN(currencyAmount) || double.IsInfinity(currencyAmount))
            return null;

        var unitPrice = Math.Round(Math.Abs(currencyAmount) / quantity, 4, MidpointRounding.AwayFromZero);
        var buffer = new MemoryStream();
        using (var json = new Utf8JsonWriter(buffer))
        {
            json.WriteStartObject();
            json.WriteNumber("v", Version);
            json.WriteNumber("t", unixSeconds);
            json.WriteString("item", item);
            json.WritePropertyName("p");
            json.WriteRawValue(unitPrice.ToString("0.####", CultureInfo.InvariantCulture));
            json.WritePropertyName("q");
            json.WriteRawValue(quantity.ToString("0.####", CultureInfo.InvariantCulture));
            json.WriteEndObject();
        }
        return Encoding.UTF8.GetString(buffer.ToArray());
    }
}

// Append-only writer. Enqueue never blocks the trade: a full queue drops the line and counts it.
// The capacity sits far above any burst seen live, because a dropped line is a missing price.
// A background loop appends whole lines, reports a nonzero dropped count at most once a minute,
// and reports its first write error once. Nothing here throws into the game.
public sealed class TradeLogStore
{
    public const int ChannelCapacity = 8192;
    private static readonly TimeSpan DropReportEvery = TimeSpan.FromMinutes(1);

    private readonly Action<string> log;
    private Channel<string>? channel;
    private Task? drainTask;
    private long dropped;
    private long droppedReported;
    private long written;
    private long writeErrors;
    private int errorLogged;
    private int ready;

    public string FilePath { get; }
    public long DroppedCount => Interlocked.Read(ref dropped);
    public long WrittenCount => Interlocked.Read(ref written);
    public long WriteErrorCount => Interlocked.Read(ref writeErrors);
    public bool IsReady => Volatile.Read(ref ready) == 1;

    // Its own directory, so the eco-app pod can mount just that read-only and never all of Storage.
    public TradeLogStore(string filePath = "Storage/TradeLog/TradeLog.jsonl", Action<string>? log = null)
    {
        FilePath = filePath;
        this.log = log ?? (_ => { });
    }

    public void Open()
    {
        if (IsReady) return;
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(FilePath) is { Length: > 0 } dir ? dir : ".");
            EnsureLineBoundary();
        }
        catch (Exception ex)
        {
            ReportErrorOnce($"cannot open {FilePath}: {ex.Message}");
            return;
        }

        channel = Channel.CreateBounded<string>(new BoundedChannelOptions(ChannelCapacity)
        {
            FullMode = BoundedChannelFullMode.Wait,
            SingleReader = true,
            SingleWriter = false,
        });
        Volatile.Write(ref ready, 1);
        drainTask = Task.Run(DrainLoopAsync);
    }

    public void Close()
    {
        Volatile.Write(ref ready, 0);
        channel?.Writer.TryComplete();
        try { drainTask?.Wait(TimeSpan.FromSeconds(5)); }
        catch { /* A stuck disk must not hang Eco's shutdown. */ }
        ReportDropped();
        channel = null;
        drainTask = null;
    }

    public void Enqueue(string? line)
    {
        if (line == null) return;
        var writer = channel?.Writer;
        if (writer == null || !IsReady || !writer.TryWrite(line)) Interlocked.Increment(ref dropped);
    }

    public void CountDropped() => Interlocked.Increment(ref dropped);

    private async Task DrainLoopAsync()
    {
        var reader = channel!.Reader;
        var batch = new StringBuilder();
        var count = 0;
        var nextReport = DateTime.UtcNow + DropReportEvery;
        while (true)
        {
            bool more;
            try
            {
                using var tick = new CancellationTokenSource(DropReportEvery);
                more = await reader.WaitToReadAsync(tick.Token).ConfigureAwait(false);
            }
            catch (OperationCanceledException)
            {
                more = true;
            }

            while (reader.TryRead(out var line))
            {
                batch.Append(line).Append('\n');
                count++;
                if (count >= 256) { Flush(batch, ref count); }
            }
            if (count > 0) Flush(batch, ref count);

            if (DateTime.UtcNow >= nextReport)
            {
                ReportDropped();
                nextReport = DateTime.UtcNow + DropReportEvery;
            }
            if (!more) break;
        }
    }

    private void Flush(StringBuilder batch, ref int count)
    {
        try
        {
            using var stream = new FileStream(FilePath, FileMode.Append, FileAccess.Write, FileShare.ReadWrite | FileShare.Delete);
            var bytes = Encoding.UTF8.GetBytes(batch.ToString());
            stream.Write(bytes, 0, bytes.Length);
            Interlocked.Add(ref written, count);
        }
        catch (Exception ex)
        {
            Interlocked.Add(ref dropped, count);
            Interlocked.Increment(ref writeErrors);
            ReportErrorOnce($"write to {FilePath} failed: {ex.Message}");
        }
        batch.Clear();
        count = 0;
    }

    // A hard stop can leave a partial last line. Start the next write on a fresh line so it stays parseable.
    private void EnsureLineBoundary()
    {
        if (!File.Exists(FilePath)) return;
        using var stream = new FileStream(FilePath, FileMode.Open, FileAccess.ReadWrite, FileShare.ReadWrite | FileShare.Delete);
        if (stream.Length == 0) return;
        stream.Seek(-1, SeekOrigin.End);
        if (stream.ReadByte() == '\n') return;
        stream.Seek(0, SeekOrigin.End);
        stream.WriteByte((byte)'\n');
    }

    private void ReportDropped()
    {
        var now = Interlocked.Read(ref dropped);
        var before = Interlocked.Exchange(ref droppedReported, now);
        if (now > before) log($"[EcoReplay] trade log dropped {now - before} lines (total {now})");
    }

    private void ReportErrorOnce(string message)
    {
        if (Interlocked.Exchange(ref errorLogged, 1) == 0) log($"[EcoReplay] trade log: {message}");
    }
}
