using Eco.Core.Plugins.Interfaces;
using Eco.Core.Utils;
using Eco.Gameplay.GameActions;
using Eco.Gameplay.Aliases;
using Eco.Gameplay.Property;
using Newtonsoft.Json;

namespace EcoReplay;

// Entry point. Eco's PluginManager instantiates IServerPlugin classes at server start.
// Initialize hooks ActionUtil: the world has loaded but action traffic has not started.
// IModKitPlugin is the marker PluginManager scans for (Eco.Server/PluginManager.cs:346); without it the plugin is never instantiated.
public class EcoReplayPlugin : IModKitPlugin, IInitializablePlugin, IShutdownablePlugin, IGameActionAware
{
    public static EcoReplayPlugin? Instance { get; private set; }

    public EventStore Store { get; } = new EventStore();

    public TradeLogStore TradeLog { get; } = new TradeLogStore(log: msg =>
        Eco.Shared.Logging.Log.WriteErrorLineLocStr(Eco.Shared.Localization.Localizer.DoStr(msg)));

    public string GetCategory() => "Mods";
    public string GetStatus()
    {
        if (!Store.IsReady) return "not initialized";
        var status = $"recording (total events: {Store.RowCount()})";
        status += $", retention: newest {Store.RetentionMaxRows:N0} rows";
        if (Store.DroppedCount > 0) status += $", dropped: {Store.DroppedCount}";
        if (Store.WriteErrorCount > 0) status += $", write errors: {Store.WriteErrorCount}";
        status += $", trade log: {TradeLog.WrittenCount} lines, {TradeLog.DroppedCount} dropped";
        return status;
    }

    public void Initialize(TimedTask timer)
    {
        Instance = this;
        Store.Open();
        TradeLog.Open();
        ActionUtil.AddListener(this);
    }

    public Task ShutdownAsync()
    {
        ActionUtil.RemoveListener(this);
        Store.Close();
        TradeLog.Close();
        return Task.CompletedTask;
    }

    // IGameActionAware: we never want to influence auth, only observe.
    public LazyResult ShouldOverrideAuth(IAlias? alias, IOwned? property, GameAction? action)
        => LazyResult.FailedNoMessage;

    public void ActionPerformed(GameAction action)
    {
        if (action is CurrencyTrade trade)
        {
            try
            {
                TradeLog.Enqueue(TradeLine.Format(
                    DateTimeOffset.UtcNow.ToUnixTimeSeconds(), trade.ItemUsed?.Name, trade.CurrencyAmount, trade.NumberOfItems));
            }
            catch
            {
                TradeLog.CountDropped();
            }
        }

        try
        {
            var row = ActionMapper.ToRow(action);
            if (row != null) Store.Insert(row);
        }
        catch (Exception ex)
        {
            // Never let a recorder bug propagate into the game loop.
            Eco.Shared.Logging.Log.WriteErrorLineLocStr(
                Eco.Shared.Localization.Localizer.DoStr(
                    $"[EcoReplay] failed to record action {action?.GetType().Name}: {ex.Message}"));
        }
    }
}
