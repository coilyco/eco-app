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
