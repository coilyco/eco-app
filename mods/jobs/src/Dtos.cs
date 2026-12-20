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
