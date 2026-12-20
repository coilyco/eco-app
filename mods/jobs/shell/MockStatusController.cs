using EcoJobsTracker;
using Microsoft.AspNetCore.Mvc;

namespace EcoJobsTracker.Shell;

// Same route and shape as the real mod's /api/v1/status, with canned players and settlements.
[ApiController]
[Route("api/v1/status")]
public class MockStatusController : ControllerBase
{
    [HttpGet]
    public ServerStatusDto Get() => new(
        new[]
        {
            new OnlinePlayerDto("coilysiren", true, 2700),
            new OnlinePlayerDto("ekans", false, 37800),
        },
        new[]
        {
            new SettlementStatusDto("Saltmarsh", 6, 113.4f, "coilysiren", true),
            new SettlementStatusDto("Redwood Hollow", 4, 55f, null, false),
        });
}
