using Eco.Gameplay.Players;
using Microsoft.AspNetCore.Mvc;

namespace EcoJobsTracker;

// Numeric in-game user id -> display name join for the action exporter, which keys Citizen by a bare id.
// Only in-process UserManager access can map it back (the admin /api/v1/users surface omits it).
[ApiController]
[Route("api/v1/citizens")]
public class CitizensApiController : ControllerBase
{
    [HttpGet]
    public IEnumerable<CitizenDto> Get()
    {
        return UserManager.Users.Select(user => new CitizenDto(user.Id, user.Name));
    }
}
