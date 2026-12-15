using System.Collections;
using Eco.Gameplay.Objects;
using static EcoStoreExporter.Reflect;

namespace EcoStoreExporter;

// Walks every live StoreComponent and flattens its shelf into StoreDto/OfferDto, by reflection.
// Eco's trade path throws NREs on orphaned stores and items removed by a mod update (surviving a save migration),
// so any referent may be null: skip-and-continue, swallow exceptions, return best-effort data. A partial shelf is correct, a 500 is not.
// Member names also drift across Eco.ReferenceAssemblies releases, so they are read by name, guarded.
public static class StoreScanner
{
    public static List<StoreDto> Scan()
    {
        var stores = new List<StoreDto>();

        try
        {
            // ForEach is the manager-owned static iterator: no singleton reach, no manual lock.
            WorldObjectManager.ForEach(wo =>
            {
                try
                {
                    var store = FindStoreComponent(wo);
                    if (store is null) return;
                    stores.Add(BuildStore(wo, store));
                }
                catch
                {
                    // Orphaned object or mid-iteration mutation. Skip this store.
                }
            });
        }
        catch
        {
            // WorldObjectManager unready during early init. Return whatever we have.
        }

        return stores;
    }

    // Matched by type name to avoid a compile-time dependency on the type's members.
    private static object? FindStoreComponent(WorldObject wo)
    {
        foreach (var component in EnumerateComponents(wo))
        {
            if (component is not null && component.GetType().Name == "StoreComponent")
            {
                return component;
            }
        }

        return null;
    }

    private static IEnumerable<object> EnumerateComponents(WorldObject wo)
    {
        // Components are exposed through one of a few accessors across Eco versions.
        var raw = GetMember(wo, "Components")
                  ?? Invoke(wo, "GetComponents")
                  ?? Invoke(wo, "GetAllComponents");

        if (raw is IEnumerable seq and not string)
        {
            foreach (var item in seq)
            {
                if (item is not null) yield return item;
            }
        }
    }

    private static StoreDto BuildStore(WorldObject wo, object store)
    {
        var name = AsString(GetMember(wo, "Name", "DisplayName"))
                   ?? AsString(GetMember(store, "Name"))
                   ?? "Unknown Store";

        var owner = AsString(GetMember(store, "Owner", "OwnerName"))
                    ?? AsString(GetMember(GetMember(wo, "Creator", "OwnerUser"), "Name"));

        var currency = AsString(GetMember(store, "CurrencyName"))
                       ?? AsString(GetMember(GetMember(store, "Currency"), "Name", "DisplayName"));

        return new StoreDto(name, owner, currency, ReadLocation(wo), ReadOffers(store));
    }

    private static LocationDto? ReadLocation(WorldObject wo)
    {
        var pos = GetMember(wo, "Position", "Position3i");
        if (pos is null) return null;

        var x = AsInt(GetMember(pos, "X"));
        var y = AsInt(GetMember(pos, "Y"));
        var z = AsInt(GetMember(pos, "Z"));
        if (x is null || y is null || z is null) return null;

        return new LocationDto(x.Value, y.Value, z.Value);
    }

    private static OfferDto[] ReadOffers(object store)
    {
        var offers = new List<OfferDto>();

        var rawOffers = GetMember(store, "AllOffers", "Offers")
                        ?? Invoke(store, "AllOffers");

        if (rawOffers is not (IEnumerable and not string)) return offers.ToArray();

        foreach (var offer in (IEnumerable)rawOffers)
        {
            if (offer is null) continue;
            try
            {
                var built = BuildOffer(offer);
                if (built is not null) offers.Add(built);
            }
            catch
            {
                // A TradeOffer whose Stack.Item was removed by a mod update.
                // Skip it rather than let one dangling item sink the shelf.
            }
        }

        return offers.ToArray();
    }

    private static OfferDto? BuildOffer(object offer)
    {
        // Store slots hold empty offers too; only export the ones with an item.
        var stack = GetMember(offer, "Stack");
        var item = GetMember(stack, "Item") ?? GetMember(offer, "Item");
        if (item is null) return null;

        var itemName = AsString(GetMember(item, "DisplayName", "MarkupName", "Name"))
                       ?? item.GetType().Name;
        var itemTypeName = item.GetType().Name;

        var buying = AsBool(GetMember(offer, "Buying", "IsBuying")) ?? false;
        var price = AsDouble(GetMember(offer, "Price")) ?? 0.0;
        var quantity = AsInt(GetMember(stack, "Quantity"))
                       ?? AsInt(GetMember(offer, "Quantity"))
                       ?? 0;

        return new OfferDto(itemName, itemTypeName, buying, price, quantity);
    }
}
