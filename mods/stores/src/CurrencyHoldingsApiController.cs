using Microsoft.AspNetCore.Mvc;

namespace EcoStoreExporter;

// Eco's ASP.NET Core host picks up [ApiController] classes from mod assemblies via AddApplicationPart, so this route
// joins /api/v1/*, guarded by Eco's admin-token middleware (X-API-Key). The mod adds no auth of its own.
// Returns, per currency, the top account balances live from CurrencyManager (consumed by eco_mcp_app/currency.py).
[ApiController]
[Route("api/v1/currency-holdings")]
public class CurrencyHoldingsApiController : ControllerBase
{
    [HttpGet]
    public IEnumerable<CurrencyHoldingsDto> Get() => CurrencyHoldingsScanner.Scan();
}
