using Eco.Core.Systems;
using Eco.Gameplay.Players;
using Eco.Gameplay.Settlements;
using Eco.Simulation.Time;
using Microsoft.AspNetCore.Mvc;

namespace EcoJobsTracker;

// What DiscordLink's Server Status embed reads in-process, so Echo's #eco-info widget can replace it.
// Each rule copies DiscordLink's own (Eco.Moose Lookups and MessageBuilder), so the two agree on every number,
// except online players, where Moose's extra Client.Connected check needs a type the reference package does not ship.
[ApiController]
[Route("api/v1/status")]
public class StatusApiController : ControllerBase
{
    [HttpGet]
    public ServerStatusDto Get()
    {
        var now = WorldTime.Seconds;
        var players = UserManager.Users
            .Where(user => user.IsOnline)
            .OrderBy(user => user.Name)
            .Select(user => new OnlinePlayerDto(user.Name, user.IsAdmin, Math.Max(0, now - user.LoginTime)))
            .ToArray();

        var settlements = Registrars.Get<Settlement>()
            .Where(settlement => settlement.IsActive)
            .OrderByDescending(settlement => settlement.CachedData.CultureRecursiveTotal)
            .Select(settlement =>
            {
                var leader = settlement.Leader != null && settlement.Leader.Occupied ? settlement.Leader.UserSet.First() : null;
                return new SettlementStatusDto(
                    settlement.Name,
                    settlement.Citizens?.Count(user => user.IsActive) ?? 0,
                    settlement.CachedData.CultureRecursiveTotal,
                    leader?.Name,
                    leader?.IsAdmin ?? false);
            })
            .ToArray();

        return new ServerStatusDto(players, settlements);
    }
}
