using EcoJobsTracker;
using Microsoft.AspNetCore.Mvc;

namespace EcoJobsTracker.Shell;

// Same routes and shapes as the real mod's /api/v1/labor-board and /api/v1/towns, with canned orders and towns.
[ApiController]
public class MockLaborBoardController : ControllerBase
{
    [HttpGet("api/v1/labor-board")]
    public LaborOrderDto[] LaborBoard() => new[]
    {
        new LaborOrderDto(4101, "Lumber", "Carpentry Table", "Haj_Abdallah", 1830, 2400,
            new[] { new RequiredSkillDto("Carpentry", 1) }, new LocationDto(612, 71, 405), "Riverton"),
        new LaborOrderDto(4377, "Refine Heart Of Palm", "Farmers Table", "Niki", 18294, 20000,
            new[] { new RequiredSkillDto("Gathering", 1) }, new LocationDto(1180, 64, 1502), "Underground Utopia"),
        new LaborOrderDto(4402, "Dig Clay", "Workbench", "Netty", 120, 120,
            Array.Empty<RequiredSkillDto>(), null, null),
    };

    [HttpGet("api/v1/towns")]
    public TownDto[] Towns() => new[]
    {
        new TownDto("Underground Utopia", new LocationDto(1150, 40, 1490), true, 2, new[]
        {
            new TownCitizenDto("thejaxx", new[] { new SpecialtyDto("Cooking", 3, 7) }),
            new TownCitizenDto("Niki", new[] { new SpecialtyDto("Gathering", 1, 7), new SpecialtyDto("Farming", 2, 7) }),
        }),
        new TownDto("Riverton", new LocationDto(640, 70, 400), true, 1, new[]
        {
            new TownCitizenDto("Haj_Abdallah", new[] { new SpecialtyDto("Carpentry", 4, 7) }),
        }),
    };
}
