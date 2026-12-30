using System.Numerics;
using Eco.Core.Systems;
using Eco.Gameplay.Components;
using Eco.Gameplay.Objects;
using Eco.Gameplay.Players;
using Eco.Gameplay.Settlements;
using Eco.Gameplay.Skills;
using Eco.Shared.IoC;
using Eco.Shared.Voxel;
using Microsoft.AspNetCore.Mvc;

namespace EcoJobsTracker;

// COI-5310: the open work orders and towns eco-mods LaborBoard shows in chat, as JSON for the eco.coilyco.ai job board.
// Selection rules copy LaborBoard's so the page and /labor agree. Read-only: nothing here writes world state.
// The order scan walks every world object, so its result is held for CacheSeconds rather than rebuilt per request.
[ApiController]
public class LaborBoardApiController : ControllerBase
{
    const double CacheSeconds = 30;
    static readonly object Gate = new();
    static (DateTime At, LaborOrderDto[] Rows)? cached;

    [HttpGet("api/v1/labor-board")]
    public LaborOrderDto[] LaborBoard()
    {
        lock (Gate)
        {
            if (cached is { } hit && (DateTime.UtcNow - hit.At).TotalSeconds < CacheSeconds) return hit.Rows;
            var rows = ScanOrders();
            cached = (DateTime.UtcNow, rows);
            return rows;
        }
    }

    [HttpGet("api/v1/towns")]
    public TownDto[] Towns() => FoundedTowns().Select(town =>
    {
        var citizens = Citizens(town).OrderBy(u => u.Name).Select(u => new TownCitizenDto(u.Name,
            u.Skillset.Skills.Where(s => s.IsSpecialty && !s.IsRoot && s.Level > 0)
                .Select(s => new SpecialtyDto(s.DisplayName, s.Level, s.MaxLevel)).ToArray())).ToArray();
        return new TownDto(town.Name, Loc(town.Position), town.IsActive, citizens.Length, citizens);
    }).ToArray();

    static LaborOrderDto[] ScanOrders()
    {
        var towns = FoundedTowns().ToList();
        var rows = new List<LaborOrderDto>();
        foreach (var obj in ServiceHolder<IWorldObjectManager>.Obj.All.ToList())
        {
            try
            {
                if (obj.IsDestroyed || !obj.TryGetComponent<CraftingComponent>(out var crafting)) continue;
                foreach (var order in crafting.WorkOrders.ToList())
                {
                    var left = order.LaborFullCost - order.LaborPerformed;
                    if (order.Finished || order.Recipe == null || left < 1f) continue;
                    var skills = (order.Recipe.RequiredSkills ?? Array.Empty<RequiresSkillAttribute>())
                        .Select(s => new RequiredSkillDto(s.SkillItem?.DisplayName ?? s.SkillType.Name, s.Level)).ToArray();
                    var recipe = (string)order.Recipe.DisplayName;
                    if (recipe.EndsWith(" Recipe")) recipe = recipe[..^7];
                    var near = towns.OrderBy(t => World.WrappedDistance(obj.Position, Pos(t))).FirstOrDefault();
                    rows.Add(new LaborOrderDto(obj.ID, recipe, obj.Name, order.Owner?.Name, left, order.LaborFullCost,
                        skills, Loc(obj.Position), near?.Name));
                }
            }
            catch (Exception)
            {
                // A partial list is valid (mods/jobs/docs/labor-board-towns.md): an object the scan cannot read cleanly is skipped.
            }
        }
        return rows.ToArray();
    }

    static IEnumerable<Settlement> FoundedTowns() => Registrars.Get<Settlement>().All().Where(s => s.Founded);

    static IEnumerable<User> Citizens(Settlement town) => Enumerable.ToList((IEnumerable<User>?)town.Citizens ?? Array.Empty<User>());

    static Vector3 Pos(Settlement town) => new(town.Position.X, town.Position.Y, town.Position.Z);

    static LocationDto Loc(Vector3 p) => new((int)MathF.Floor(p.X), (int)MathF.Floor(p.Y), (int)MathF.Floor(p.Z));
}
