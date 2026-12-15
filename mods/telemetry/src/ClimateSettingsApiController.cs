// Copyright (c) Kai Ase Siren. Licensed under the MIT License.

namespace EcoTelemetry;

using Microsoft.AspNetCore.Mvc;

// Read-only surface for the live per-server climate ruleset (EcoDef.Obj.ClimateSettings), which Eco exposes no HTTP endpoint for.
// Eco's host picks up [ApiController] classes via AddApplicationPart, under /api/v1/* guarded by the admin-token middleware (X-API-Key). No auth of its own.
// A 404 (settings unreadable, e.g. before the simulation is up) is a valid answer: the Python consumer treats any non-200 as endpoint absent.
// The body is rendered by WireJson and returned as content, never as the DTO: Eco's Newtonsoft resolver serializes double? as `{}`, which the consumer read as no usable value.
[ApiController]
[Route("api/v1/climate-settings")]
public class ClimateSettingsApiController : ControllerBase
{
    [HttpGet]
    public ActionResult Get()
    {
        var dto = ClimateSettingsReader.Read();
        return dto is null ? this.NotFound() : this.Content(WireJson.Render(dto), "application/json");
    }
}
