using Eco.Gameplay.GameActions;
using Eco.Gameplay.Players;

namespace EcoReplay;

// Flatten a GameAction into the (citizen, action_type, time, body_json) columns of the event store.
// The body is bounded by BodySerializer, which never deep-walks Eco entities (huge self-referential graphs).
public static class ActionMapper
{
    public static EventRow? ToRow(GameAction action)
    {
        if (action == null) return null;

        var actionType = action.GetType().Name;
        var nowUnix = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var gameTime = action.Time;
        string? citizen;
        string body;

        // ItemCraftedAction fires once per WorkOrder.CompleteIteration (one row per output iteration, not the requested quantity).
        // Fixed scalar-only body: this path runs hundreds of thousands of times per cycle and must never walk a station, item, or inventory graph.
        if (action is ItemCraftedAction crafted)
        {
            citizen = crafted.Citizen?.Name;
            body = CraftedIterationBody.Serialize(
                item: crafted.ItemUsed?.Name,
                station: crafted.WorldObjectItem?.Name,
                byproduct: crafted.Byproduct?.Name,
                position: crafted.ActionLocation.ToString());
        }
        else
        {
            citizen = TryGetCitizenName(action);
            body = BodySerializer.Serialize(action);
        }

        return new EventRow
        {
            UnixTimeSeconds = nowUnix,
            GameTimeSeconds = gameTime,
            ActionType = actionType,
            Citizen = citizen,
            BodyJson = body,
        };
    }

    private static string? TryGetCitizenName(GameAction action)
    {
        // GameAction subclasses name this differently, most commonly `Citizen` of type User. Reflection avoids knowing each shape.
        var prop = action.GetType().GetProperty("Citizen");
        if (prop?.GetValue(action) is User user)
            return user.Name;

        var field = action.GetType().GetField("Citizen");
        if (field?.GetValue(action) is User user2)
            return user2.Name;

        return null;
    }
}
