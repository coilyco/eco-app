using Microsoft.AspNetCore.Mvc;

namespace EcoStoreExporter;

// Eco's ASP.NET Core host picks up [ApiController] classes from mod assemblies via AddApplicationPart, so this route
// joins /api/v1/*, guarded by Eco's admin-token middleware (X-API-Key). The mod adds no auth of its own.
// Returns the current shelf of every live store.
[ApiController]
[Route("api/v1/stores")]
public class StoresApiController : ControllerBase
{
    [HttpGet]
    public IEnumerable<StoreDto> Get() => StoreScanner.Scan();
}
