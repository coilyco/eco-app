// Copyright (c) Kai Ase Siren. Licensed under the MIT License.

namespace EcoTelemetry;

using System.Text.Json;
using System.Text.Json.Serialization;

// Renders a response DTO with System.Text.Json instead of Eco's MVC formatter. Eco's Newtonsoft setup
// (NewtonsoftUtils.cs, ExpandableObjectContractResolver) turns every non-primitive, non-enum value type into an object contract,
// so Nullable<double> and Nullable<bool> came out as `{}` live while string, array and plain-int fields were fine.
// Controllers here return this string as content, never the DTO. Any new DTO with a nullable struct field must go the same way (the tests assert on the bytes).
internal static class WireJson
{
    private static readonly JsonSerializerOptions Options = new()
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.Never,
        WriteIndented = false,
    };

    public static string Render<T>(T value) => JsonSerializer.Serialize(value, Options);
}
