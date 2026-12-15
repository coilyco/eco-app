using System.Text.Json.Serialization;
using Newtonsoft.Json;

namespace EcoStoreExporter;

// Dual JSON attributes so DTOs serialize camelCase under System.Text.Json (shell harness) or Newtonsoft (Eco's web pipeline).

// `Buying` is from the STORE's point of view: true = the store buys (players sell to it), false = it sells.
// `Quantity` is stock for a sell offer, amount still wanted for a buy offer. `Price` is in the store's `Currency`.
public record OfferDto(
    [property: JsonPropertyName("item"), JsonProperty("item")] string Item,
    [property: JsonPropertyName("itemTypeName"), JsonProperty("itemTypeName")] string? ItemTypeName,
    [property: JsonPropertyName("buying"), JsonProperty("buying")] bool Buying,
    [property: JsonPropertyName("price"), JsonProperty("price")] double Price,
    [property: JsonPropertyName("quantity"), JsonProperty("quantity")] int Quantity);

// World coordinates rounded to whole blocks. Null when the position could not be read (orphaned store).
public record LocationDto(
    [property: JsonPropertyName("x"), JsonProperty("x")] int X,
    [property: JsonPropertyName("y"), JsonProperty("y")] int Y,
    [property: JsonPropertyName("z"), JsonProperty("z")] int Z);

// One live store shelf. `Owner` and `Currency` are nullable: an unowned or currency-less store is legal in Eco.
public record StoreDto(
    [property: JsonPropertyName("name"), JsonProperty("name")] string Name,
    [property: JsonPropertyName("owner"), JsonProperty("owner")] string? Owner,
    [property: JsonPropertyName("currency"), JsonProperty("currency")] string? Currency,
    [property: JsonPropertyName("location"), JsonProperty("location")] LocationDto? Location,
    [property: JsonPropertyName("offers"), JsonProperty("offers")] OfferDto[] Offers);

// One account's balance in a single currency. `Holder` is the resolved owner citizen name, null when the account
// has no single resolvable owner (government/company account, or a user the join missed).
public record HolderDto(
    [property: JsonPropertyName("account"), JsonProperty("account")] string Account,
    [property: JsonPropertyName("holder"), JsonProperty("holder")] string? Holder,
    [property: JsonPropertyName("balance"), JsonProperty("balance")] double Balance);

// Per-currency top holders plus totals. `Backed` is best-effort (null when the money-type could not be read).
// `AccountsCounted` and `TotalHoldings` cover ALL accounts, not just the truncated `TopHolders`.
public record CurrencyHoldingsDto(
    [property: JsonPropertyName("currency"), JsonProperty("currency")] string Currency,
    // The Currency's in-game id as a string. CurrencyTrade rows are keyed by this id, not name, so without it
    // trades cannot be joined to their currency. Null when unreadable.
    [property: JsonPropertyName("id"), JsonProperty("id")] string? Id,
    [property: JsonPropertyName("backed"), JsonProperty("backed")] bool? Backed,
    [property: JsonPropertyName("accountsCounted"), JsonProperty("accountsCounted")] int AccountsCounted,
    [property: JsonPropertyName("totalHoldings"), JsonProperty("totalHoldings")] double TotalHoldings,
    [property: JsonPropertyName("topHolders"), JsonProperty("topHolders")] HolderDto[] TopHolders);
