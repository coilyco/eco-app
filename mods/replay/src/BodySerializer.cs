using System.Collections;
using Newtonsoft.Json;
using Newtonsoft.Json.Serialization;

namespace EcoReplay;

// Bounded, flat JSON snapshot of a GameAction. The bound is structural (MaxDepth does nothing for breadth):
// only allow-listed scalar types serialize as values, everything else collapses to a summary string.
// Free of Eco dependencies so it can be unit-tested against synthetic objects.
public static class BodySerializer
{
    public const int MaxBodyBytes = 16 * 1024;

    // Cap on counting a lazy enumerable; ICollection types report Count in O(1) and never reach it.
    private const int EnumerateCountCap = 1000;

    private static readonly JsonSerializerSettings Settings = new()
    {
        ReferenceLoopHandling = ReferenceLoopHandling.Ignore,
        NullValueHandling = NullValueHandling.Ignore,
        MaxDepth = 2,
        Error = (_, args) => args.ErrorContext.Handled = true,
        ContractResolver = new ShallowResolver(),
        Formatting = Formatting.None,
    };

    public static string Serialize(object? value)
    {
        if (value == null) return "{}";

        string body;
        try
        {
            body = JsonConvert.SerializeObject(value, Settings);
        }
        catch
        {
            return "{}";
        }

        if (System.Text.Encoding.UTF8.GetByteCount(body) > MaxBodyBytes)
        {
            body = JsonConvert.SerializeObject(new
            {
                truncated = true,
                action_type = value.GetType().Name,
            });
        }
        return body;
    }

    internal static bool IsSafeScalar(Type type)
    {
        var t = Nullable.GetUnderlyingType(type) ?? type;
        if (t.IsEnum) return true;
        if (t.IsPrimitive) return true; // bool, char, byte..long, float, double, nint...
        return t == typeof(string)
            || t == typeof(decimal)
            || t == typeof(DateTime)
            || t == typeof(DateTimeOffset)
            || t == typeof(TimeSpan)
            || t == typeof(Guid);
    }

    // Cap on a struct ToString so a chatty override cannot widen the body.
    internal const int MaxStructTextChars = 128;

    // ToString text, or the type name when it only inherits ValueType.ToString.
    internal static string StructText(object value, Type type)
    {
        var toString = type.GetMethod("ToString", Type.EmptyTypes);
        if (toString == null || toString.DeclaringType != type) return type.Name;
        string? text;
        try
        {
            text = value.ToString();
        }
        catch
        {
            return type.Name;
        }
        if (string.IsNullOrEmpty(text)) return type.Name;
        return text.Length <= MaxStructTextChars ? text : text[..MaxStructTextChars];
    }

    internal static string SummarizeEnumerable(IEnumerable items)
    {
        // Most collections implement non-generic ICollection and report Count in O(1).
        if (items is ICollection c) return $"<{c.Count} items>";

        var n = 0;
        foreach (var _ in items)
        {
            if (++n > EnumerateCountCap) return $"<{EnumerateCountCap}+ items>";
        }
        return $"<{n} items>";
    }
}

// Collapses every non-scalar property to a runtime summary so Newtonsoft never recurses into an entity graph.
internal sealed class ShallowResolver : DefaultContractResolver
{
    protected override JsonProperty CreateProperty(
        System.Reflection.MemberInfo member, MemberSerialization memberSerialization)
    {
        var prop = base.CreateProperty(member, memberSerialization);
        var declared = prop.PropertyType;

        // A declared safe scalar can only hold a safe scalar; everything else is summarized at runtime.
        if (declared == null || !BodySerializer.IsSafeScalar(declared))
        {
            prop.ValueProvider = new SummaryValueProvider(prop.ValueProvider!);

            // Retype to object so Newtonsoft resolves the contract from the runtime value: a sealed declared type is final,
            // which would serialize our summary string against the entity contract and emit `{}`.
            prop.PropertyType = typeof(object);
        }
        return prop;
    }
}

// Value provider returning a bounded summary (scalar, display name, count, or type name), never a complex object.
internal sealed class SummaryValueProvider : IValueProvider
{
    private readonly IValueProvider inner;
    public SummaryValueProvider(IValueProvider inner) => this.inner = inner;

    public object? GetValue(object target)
    {
        object? v;
        try
        {
            v = inner.GetValue(target);
        }
        catch
        {
            return null;
        }
        if (v == null) return null;

        var t = v.GetType();

        if (BodySerializer.IsSafeScalar(t)) return v;

        // Before the name lookup so an enumerable entity is still summarized.
        if (v is IEnumerable en) return BodySerializer.SummarizeEnumerable(en);

        // Value types with their own ToString (Vector3i) summarize as that text, not the type name.
        if (t.IsValueType) return BodySerializer.StructText(v, t);

        try
        {
            var nameProp = t.GetProperty("Name");
            if (nameProp != null
                && nameProp.GetIndexParameters().Length == 0
                && nameProp.GetValue(v) is string s
                && s.Length > 0)
            {
                return s;
            }
        }
        catch
        {
            // Fall through to the type label below.
        }

        return t.Name;
    }

    public void SetValue(object target, object? value) => inner.SetValue(target, value!);
}
