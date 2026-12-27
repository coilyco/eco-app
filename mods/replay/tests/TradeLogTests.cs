using System.Text.Json;
using Xunit;

namespace EcoReplay.Tests;

public class TradeLogTests
{
    [Fact]
    public void Format_WritesOnlyTheSpecFields()
    {
        var line = TradeLine.Format(1798349797, "IronBarItem", 48f, 80f);

        Assert.Equal("""{"v":1,"t":1798349797,"item":"IronBarItem","p":0.6,"q":80}""", line);
    }

    [Fact]
    public void Format_RoundsUnitPriceToFourDecimals()
    {
        using var doc = JsonDocument.Parse(TradeLine.Format(1, "CornItem", 10, 3)!);

        Assert.Equal(3.3333m, doc.RootElement.GetProperty("p").GetDecimal());
    }

    [Theory]
    [InlineData(null, 1.0, 1.0)]
    [InlineData("", 1.0, 1.0)]
    [InlineData("CornItem", 1.0, 0.0)]
    [InlineData("CornItem", double.NaN, 1.0)]
    public void Format_SkipsASaleItCannotPrice(string? item, double amount, double quantity)
    {
        Assert.Null(TradeLine.Format(1, item, amount, quantity));
    }

    [Fact]
    public void Store_AppendsOneParseableLinePerSale_AndDropsNone()
    {
        var path = Path.Combine(Path.GetTempPath(), $"tradelog-{Guid.NewGuid():N}.jsonl");
        var store = new TradeLogStore(path);
        try
        {
            store.Open();
            for (var i = 0; i < 5000; i++) store.Enqueue(TradeLine.Format(i, "IronBarItem", 2, 4));
            store.Close();

            var lines = File.ReadAllLines(path);
            Assert.Equal(5000, lines.Length);
            Assert.All(lines, l => JsonDocument.Parse(l).Dispose());
            Assert.Equal(0, store.DroppedCount);
            Assert.Equal(5000, store.WrittenCount);
        }
        finally
        {
            File.Delete(path);
        }
    }

    [Fact]
    public void Store_CreatesItsDirectoryAtOpenBeforeAnySale()
    {
        var root = Path.Combine(Path.GetTempPath(), $"tradelog-{Guid.NewGuid():N}");
        var store = new TradeLogStore(Path.Combine(root, "TradeLog", "TradeLog.jsonl"));
        try
        {
            store.Open();
            Assert.True(Directory.Exists(Path.Combine(root, "TradeLog")));
            store.Close();
        }
        finally
        {
            Directory.Delete(root, recursive: true);
        }
    }

    [Fact]
    public void Store_StartsOnAFreshLineAfterAPartialWrite()
    {
        var path = Path.Combine(Path.GetTempPath(), $"tradelog-{Guid.NewGuid():N}.jsonl");
        File.WriteAllText(path, """{"v":1,"t":1,"item":"Corn""");
        var store = new TradeLogStore(path);
        try
        {
            store.Open();
            store.Enqueue(TradeLine.Format(2, "CornItem", 1, 1));
            store.Close();

            var lines = File.ReadAllLines(path);
            Assert.Equal(2, lines.Length);
            Assert.Equal("""{"v":1,"t":2,"item":"CornItem","p":1,"q":1}""", lines[1]);
        }
        finally
        {
            File.Delete(path);
        }
    }

    [Fact]
    public void Store_UnwritablePathLogsOnceAndNeverThrows()
    {
        var messages = new List<string>();
        var path = Path.Combine(Path.GetTempPath(), $"tradelog-{Guid.NewGuid():N}", "x", "TradeLog.jsonl");
        var store = new TradeLogStore(path, messages.Add);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        Directory.CreateDirectory(path); // a directory where the file should be
        try
        {
            store.Open();
            store.Enqueue(TradeLine.Format(1, "CornItem", 1, 1));
            store.Enqueue(TradeLine.Format(2, "CornItem", 1, 1));
            store.Close();

            Assert.Single(messages, m => m.Contains("trade log:"));
            Assert.Equal(0, store.WrittenCount);
        }
        finally
        {
            Directory.Delete(Path.GetDirectoryName(Path.GetDirectoryName(path)!)!, recursive: true);
        }
    }
}
