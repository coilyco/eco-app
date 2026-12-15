using EcoStoreExporter;
using Microsoft.AspNetCore.Mvc;

namespace EcoStoreExporter.Shell;

// Same route and DTOs as the real mod with canned data, for developing the Python consumer without booting Eco.
// Covers a backed currency across several accounts (one government account, null holder) and a personal currency.
[ApiController]
[Route("api/v1/currency-holdings")]
public class MockCurrencyHoldingsController : ControllerBase
{
    [HttpGet]
    public IEnumerable<CurrencyHoldingsDto> Get()
    {
        return new[]
        {
            new CurrencyHoldingsDto(
                Currency: "Sirens Credit",
                // Join key the action exporter writes into CurrencyTrade rows.
                Id: "2533707",
                Backed: true,
                AccountsCounted: 4,
                TotalHoldings: 18250.0,
                TopHolders: new[]
                {
                    new HolderDto("Treasury", null, 9000.0),
                    new HolderDto("redwood's Personal Account", "redwood", 5200.0),
                    new HolderDto("salt's Personal Account", "salt", 3050.0),
                    new HolderDto("Roadside Stall Account", "corn_grower", 1000.0),
                }),
            new CurrencyHoldingsDto(
                Currency: "redwood Credit",
                Id: "2967954",
                Backed: false,
                AccountsCounted: 2,
                TotalHoldings: 640.0,
                TopHolders: new[]
                {
                    new HolderDto("redwood's Personal Account", "redwood", 600.0),
                    new HolderDto("salt's Personal Account", "salt", 40.0),
                }),
        };
    }
}
