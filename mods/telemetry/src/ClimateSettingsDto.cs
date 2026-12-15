// Copyright (c) Kai Ase Siren. Licensed under the MIT License.

namespace EcoTelemetry;

using System.Text.Json.Serialization;
using Newtonsoft.Json;

// The live per-server climate ruleset, read off EcoDef.Obj.ClimateSettings.
// Dual JSON attributes so it serializes camelCase under Newtonsoft (Eco) and System.Text.Json alike.
// Every field is nullable: ClimateSettingsReader leaves a value null when unreadable, and the consumer falls back to the documented Eco default for just that field.
public record ClimateSettingsDto(
    [property: JsonPropertyName("minCo2Ppm"), JsonProperty("minCo2Ppm")] double? MinCo2Ppm,
    [property: JsonPropertyName("temperatureThresholdPpm"), JsonProperty("temperatureThresholdPpm")] double? TemperatureThresholdPpm,
    [property: JsonPropertyName("co2PpmPerDegree"), JsonProperty("co2PpmPerDegree")] double? Co2PpmPerDegree,
    [property: JsonPropertyName("seaLevelThresholdPpm"), JsonProperty("seaLevelThresholdPpm")] double? SeaLevelThresholdPpm,
    [property: JsonPropertyName("co2PpmPerMeter"), JsonProperty("co2PpmPerMeter")] double? Co2PpmPerMeter,
    [property: JsonPropertyName("pollutionMultiplier"), JsonProperty("pollutionMultiplier")] double? PollutionMultiplier,
    [property: JsonPropertyName("maxCo2PerDayFromAnimals"), JsonProperty("maxCo2PerDayFromAnimals")] double? MaxCo2PerDayFromAnimals,
    [property: JsonPropertyName("minCo2PerDayFromPlants"), JsonProperty("minCo2PerDayFromPlants")] double? MinCo2PerDayFromPlants,
    // The caps on how far the sim may move.
    // Trailing and defaulted, so callers built before they existed still compile.
    [property: JsonPropertyName("maxSeaLevelRise"), JsonProperty("maxSeaLevelRise")] double? MaxSeaLevelRise = null,
    [property: JsonPropertyName("maxSeaLevelRiseRatePerDay"), JsonProperty("maxSeaLevelRiseRatePerDay")] double? MaxSeaLevelRiseRatePerDay = null,
    [property: JsonPropertyName("maxTemperatureRise"), JsonProperty("maxTemperatureRise")] double? MaxTemperatureRise = null,
    [property: JsonPropertyName("maxTemperatureChangePerDay"), JsonProperty("maxTemperatureChangePerDay")] double? MaxTemperatureChangePerDay = null,
    // Eco 14.3's temperature-driven sea level, in place of the two CO2 sea fields above.
    [property: JsonPropertyName("seaLevelTemperatureDeltaC"), JsonProperty("seaLevelTemperatureDeltaC")] double? SeaLevelTemperatureDeltaC = null,
    [property: JsonPropertyName("degreesPerSeaLevelMeter"), JsonProperty("degreesPerSeaLevelMeter")] double? DegreesPerSeaLevelMeter = null);
