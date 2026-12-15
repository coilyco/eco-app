// Copyright (c) Kai Ase Siren. Licensed under the MIT License.

namespace EcoTelemetry;

using System;
using System.Globalization;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;

// Read-only list of every air-polluting device in the world: type, owner, position, configured emission rate, and whether it is running.
// Same hosting and auth as ClimateSettingsApiController (admin-token X-API-Key, no auth of its own). A 404 (object manager unreadable)
// reads as endpoint absent to the Python consumer. A cold start answers 503 while the first pass runs.
// The body is rendered by WireJson and returned as content, never as DTOs, with rows from PolluterSnapshotCache.
// Server-Timing reports how long the pass took. The X-Polluters-Typed-* headers carry the typed cross-check count and rate sum a seat compares against the body.
[ApiController]
[Route("api/v1/polluters")]
public class PolluterApiController : ControllerBase
{
    private static readonly TimeSpan SnapshotTtl = TimeSpan.FromSeconds(30);

    // Shorter than the 10s the eco-app caller allows, so a cold start answers 503
    // instead of timing the caller out.
    private static readonly TimeSpan FirstPassWait = TimeSpan.FromSeconds(4);

    private static readonly PolluterSnapshotCache Cache = new(PolluterReader.Scan, SnapshotTtl, TimeProvider.System);

    [HttpGet]
    public async Task<ActionResult> Get()
    {
        var result = await Cache.GetAsync(FirstPassWait).ConfigureAwait(false);

        switch (result.Status)
        {
            case PolluterSnapshotCache.Status.Ready when result.Scan is { } scan:
                var age = DateTimeOffset.UtcNow - scan.CompletedUtc;
                this.Response.Headers["Server-Timing"] = $"scan;dur={scan.ScanMs.ToString("F1", CultureInfo.InvariantCulture)}";
                this.Response.Headers["X-Polluters-Visited"] = scan.ObjectsVisited.ToString(CultureInfo.InvariantCulture);
                this.Response.Headers["X-Polluters-Typed-Rows"] = scan.TypedRows.ToString(CultureInfo.InvariantCulture);
                this.Response.Headers["X-Polluters-Typed-Rate-Sum"] = scan.TypedRateSum.ToString("R", CultureInfo.InvariantCulture);
                this.Response.Headers["X-Polluters-Age-Ms"] = ((long)age.TotalMilliseconds).ToString(CultureInfo.InvariantCulture);
                return this.Content(WireJson.Render(scan.Rows), "application/json");
            case PolluterSnapshotCache.Status.Warming:
                this.Response.Headers["Retry-After"] = "5";
                return this.StatusCode(StatusCodes.Status503ServiceUnavailable);
            default:
                return this.NotFound();
        }
    }
}
