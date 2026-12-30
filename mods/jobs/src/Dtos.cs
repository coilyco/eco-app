using System.Text.Json.Serialization;
using Newtonsoft.Json;

namespace EcoJobsTracker;

// Dual JSON attributes so DTOs serialize camelCase under System.Text.Json (shell harness) or Newtonsoft (Eco's web pipeline).
public record SpecialtyDto(
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name,
    [property: JsonPropertyName("level"), JsonProperty("level")] int Level,
    [property: JsonPropertyName("maxLevel"), JsonProperty("maxLevel")] int MaxLevel);

// lastSeen is an ISO-8601 UTC timestamp or null (never logged in). Roles are
// literal Eco demographic names. In particular, "Active" and "Long Term" are
// memberships maintained by Eco, not activity windows inferred by eco-app.
public record PlayerSkillsDto(
    [property: JsonPropertyName("player"), JsonProperty("player")] string Player,
    [property: JsonPropertyName("lastSeen"), JsonProperty("lastSeen")] string? LastSeen,
    [property: JsonPropertyName("roles"), JsonProperty("roles")] string[] Roles,
    [property: JsonPropertyName("specialties"), JsonProperty("specialties")] SpecialtyDto[] Specialties);

// id is the numeric in-game user id the action exporter keys Citizen by; name is the display name.
public record CitizenDto(
    [property: JsonPropertyName("id"), JsonProperty("id")] int Id,
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name);

// /api/v1/status, the facts DiscordLink's Server Status embed computes in-process (COI-5436).
// sessionSeconds is world seconds since login. culture is the settlement's recursive culture
// total, the number DiscordLink labels "Influence".
public record OnlinePlayerDto(
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name,
    [property: JsonPropertyName("isAdmin"), JsonProperty("isAdmin")] bool IsAdmin,
    [property: JsonPropertyName("sessionSeconds"), JsonProperty("sessionSeconds")] double SessionSeconds);

public record SettlementStatusDto(
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name,
    [property: JsonPropertyName("activeCitizens"), JsonProperty("activeCitizens")] int ActiveCitizens,
    [property: JsonPropertyName("culture"), JsonProperty("culture")] float Culture,
    [property: JsonPropertyName("leader"), JsonProperty("leader")] string? Leader,
    [property: JsonPropertyName("leaderIsAdmin"), JsonProperty("leaderIsAdmin")] bool LeaderIsAdmin);

public record ServerStatusDto(
    [property: JsonPropertyName("players"), JsonProperty("players")] OnlinePlayerDto[] Players,
    [property: JsonPropertyName("settlements"), JsonProperty("settlements")] SettlementStatusDto[] Settlements);

// /api/v1/labor-board and /api/v1/towns (COI-5310), the facts eco-mods LaborBoard's /labor and /towns read in-process.
// Contract: mods/jobs/docs/labor-board-towns.md. A skill's `name` is its DisplayName in both requiredSkills and specialties,
// so the page matches an order's need to a town's holders by string.
public record LocationDto(
    [property: JsonPropertyName("x"), JsonProperty("x")] int X,
    [property: JsonPropertyName("y"), JsonProperty("y")] int Y,
    [property: JsonPropertyName("z"), JsonProperty("z")] int Z);

public record RequiredSkillDto(
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name,
    [property: JsonPropertyName("level"), JsonProperty("level")] int Level);

public record LaborOrderDto(
    [property: JsonPropertyName("tableId"), JsonProperty("tableId")] int TableId,
    [property: JsonPropertyName("recipe"), JsonProperty("recipe")] string Recipe,
    [property: JsonPropertyName("table"), JsonProperty("table")] string Table,
    [property: JsonPropertyName("owner"), JsonProperty("owner")] string? Owner,
    [property: JsonPropertyName("laborLeft"), JsonProperty("laborLeft")] float LaborLeft,
    [property: JsonPropertyName("laborTotal"), JsonProperty("laborTotal")] float LaborTotal,
    [property: JsonPropertyName("requiredSkills"), JsonProperty("requiredSkills")] RequiredSkillDto[] RequiredSkills,
    [property: JsonPropertyName("location"), JsonProperty("location")] LocationDto? Location,
    [property: JsonPropertyName("nearestTown"), JsonProperty("nearestTown")] string? NearestTown);

public record TownCitizenDto(
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name,
    [property: JsonPropertyName("specialties"), JsonProperty("specialties")] SpecialtyDto[] Specialties);

public record TownDto(
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name,
    [property: JsonPropertyName("location"), JsonProperty("location")] LocationDto? Location,
    [property: JsonPropertyName("active"), JsonProperty("active")] bool Active,
    [property: JsonPropertyName("citizenCount"), JsonProperty("citizenCount")] int CitizenCount,
    [property: JsonPropertyName("citizens"), JsonProperty("citizens")] TownCitizenDto[] Citizens);
