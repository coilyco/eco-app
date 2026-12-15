using Eco.Gameplay.Players;
using static EcoStoreExporter.Reflect;

namespace EcoStoreExporter;

// Per-currency top account balances, reached by reflection so the mod keeps compiling when the
// Eco.Gameplay.Economy graph renames members across releases (the compile gate is this mod's only CI signal):
// a wrong guess degrades to an empty response. Orphaned accounts and removed currencies can survive save
// migrations, so every hop is null- and exception-guarded. UserManager is the one typed touchpoint. A partial table is correct, a 500 is not.
public static class CurrencyHoldingsScanner
{
    // Per-currency truncation only: totals cover ALL accounts, so the money-supply figure is never distorted.
    private const int TopHoldersCap = 25;

    // Tried in order. The assembly is not assumed - Reflect.FindType scans every loaded assembly.
    private static readonly string[] CurrencyManagerTypes =
    {
        "Eco.Gameplay.Economy.CurrencyManager",
        "Eco.Gameplay.Economy.Money.CurrencyManager",
    };

    private static readonly string[] BankAccountManagerTypes =
    {
        "Eco.Gameplay.Economy.BankAccountManager",
        "Eco.Gameplay.Economy.Money.BankAccountManager",
    };

    private static readonly string[] BankAccountTypes =
    {
        "Eco.Gameplay.Economy.BankAccount",
        "Eco.Gameplay.Economy.Money.BankAccount",
    };

    public static List<CurrencyHoldingsDto> Scan()
    {
        try
        {
            var names = BuildUserNameMap();

            // Reference identity keys holdings back to the manager's Currency object, even when two share a display name.
            var byCurrency = new Dictionary<object, CurrencyAcc>(ReferenceEqualityComparer.Instance);

            // Seed from the roster so a currency with zero holdings still appears.
            foreach (var currency in EnumerateCurrencies())
            {
                Acc(byCurrency, currency);
            }

            foreach (var account in EnumerateAccounts())
            {
                FoldAccount(account, names, byCurrency);
            }

            var result = new List<CurrencyHoldingsDto>(byCurrency.Count);
            foreach (var acc in byCurrency.Values)
            {
                result.Add(acc.Build(TopHoldersCap));
            }

            result.Sort((a, b) => b.TotalHoldings.CompareTo(a.TotalHoldings));
            return result;
        }
        catch
        {
            // Best-effort: manager unready or economy graph moved. Empty list, never a 500.
            return new List<CurrencyHoldingsDto>();
        }
    }


    private static IEnumerable<object> EnumerateCurrencies()
    {
        var manager = FindType(CurrencyManagerTypes);
        var currencies = GetStaticMember(manager, "Currencies", "AllCurrencies", "ActiveCurrencies");
        return AsSequence(currencies);
    }

    private static CurrencyAcc Acc(Dictionary<object, CurrencyAcc> map, object currency)
    {
        if (!map.TryGetValue(currency, out var acc))
        {
            acc = new CurrencyAcc(
                name: AsString(GetMember(currency, "Name", "MarkupName", "DisplayName")) ?? "Unknown Currency",
                // Join key the action exporter writes into CurrencyTrade rows.
                id: AsString(GetMember(currency, "Id", "CurrencyId", "ObjectId")),
                backed: ReadBacked(currency));
            map[currency] = acc;
        }

        return acc;
    }

    private static bool? ReadBacked(object currency)
    {
        var direct = AsBool(GetMember(currency, "Backed", "IsBacked"));
        if (direct is not null) return direct;

        // MoneyType is an enum on Eco's Currency: minted/backed vs personal/credit.
        var moneyType = AsString(GetMember(currency, "MoneyType", "CurrencyType"));
        if (moneyType is not null)
        {
            var lowered = moneyType.ToLowerInvariant();
            if (lowered.Contains("back") || lowered.Contains("mint")) return true;
            if (lowered.Contains("personal") || lowered.Contains("credit")) return false;
        }

        if (GetMember(currency, "BackingItem", "Backing") is not null) return true;

        return null;
    }


    private static IEnumerable<object> EnumerateAccounts()
    {
        // Fallback chain: currency manager, BankAccountManager singleton, then Registrars.Get<BankAccount>().
        var manager = FindType(CurrencyManagerTypes);
        var fromManager = GetStaticMember(manager, "Accounts", "AllAccounts", "BankAccounts");
        var seq = AsSequence(fromManager).ToList();
        if (seq.Count > 0) return seq;

        var bamType = FindType(BankAccountManagerTypes);
        var bamObj = GetStaticMember(bamType, "Obj", "Instance", "Manager");
        var fromBam = GetMember(bamObj, "Accounts", "AllAccounts", "BankAccounts")
                      ?? GetStaticMember(bamType, "Accounts", "AllAccounts", "BankAccounts");
        seq = AsSequence(fromBam).ToList();
        if (seq.Count > 0) return seq;

        var registrars = FindType("Eco.Core.Systems.Registrars", "Eco.Shared.Systems.Registrars");
        var accountType = FindType(BankAccountTypes);
        var fromRegistrar = InvokeStaticGeneric(registrars, accountType, "Get", "All", "GetAll");
        return AsSequence(fromRegistrar).ToList();
    }

    private static void FoldAccount(object account, Dictionary<int, string> names, Dictionary<object, CurrencyAcc> byCurrency)
    {
        try
        {
            var accountName = AsString(GetMember(account, "Name", "MarkupName", "DisplayName")) ?? "Bank Account";
            var holder = ResolveHolder(account, names);

            // CurrencyHoldings is a ControllerDictionary, so enumerating it yields KeyValuePairs: prefer `.Values`,
            // and fall back to a plain-list accessor on versions that expose one.
            var holdingsObj = GetMember(account, "CurrencyHoldings", "Holdings", "CurrencyHolding")
                              ?? Invoke(account, "GetCurrencyHoldings");
            var holdings = GetMember(holdingsObj, "Values") ?? holdingsObj;

            foreach (var raw in AsSequence(holdings))
            {
                try
                {
                    // A CurrencyHolding exposes .Currency directly; a KeyValuePair (fallback path) carries it under .Value.
                    var holding = GetMember(raw, "Currency") is not null ? raw : GetMember(raw, "Value") ?? raw;

                    var currency = GetMember(holding, "Currency");
                    if (currency is null) continue;

                    var val = AsDouble(GetMember(holding, "Val", "Amount", "Value", "HoldingVal", "Balance"));
                    if (val is null || val.Value <= 0) continue; // skip zero/negative dust

                    Acc(byCurrency, currency).Add(accountName, holder, val.Value);
                }
                catch
                {
                    // A holding whose Currency reference dangles. Skip it.
                }
            }
        }
        catch
        {
            // Orphaned account. Skip it rather than sink the whole export.
        }
    }

    // Owning citizen name via UserManager. Null for government/company accounts (the account name carries those).
    private static string? ResolveHolder(object account, Dictionary<int, string> names)
    {
        // AccountOwner is Eco's single-owner accessor; Creator/AnyUser are best-effort fallbacks.
        var owner = GetMember(account, "AccountOwner", "Creator", "OwnerUser", "Owner", "AnyUser", "Player");
        if (owner is null) return null;

        var direct = AsString(GetMember(owner, "Name", "DisplayName", "MarkupName"));
        if (direct is not null) return direct;

        var id = AsInt(GetMember(owner, "Id", "UserId"));
        if (id is not null && names.TryGetValue(id.Value, out var name)) return name;

        return null;
    }


    private static Dictionary<int, string> BuildUserNameMap()
    {
        var map = new Dictionary<int, string>();
        try
        {
            foreach (var user in UserManager.Users)
            {
                if (user is null) continue;
                if (!string.IsNullOrWhiteSpace(user.Name)) map[user.Id] = user.Name;
            }
        }
        catch
        {
            // UserManager unready during early init. Fall back to account names.
        }

        return map;
    }

    private sealed class CurrencyAcc
    {
        private readonly string name;
        private readonly string? id;
        private readonly bool? backed;
        private readonly List<HolderDto> holders = new();
        private int accountsCounted;
        private double totalHoldings;

        public CurrencyAcc(string name, string? id, bool? backed)
        {
            this.name = name;
            this.id = id;
            this.backed = backed;
        }

        public void Add(string account, string? holder, double balance)
        {
            this.accountsCounted++;
            this.totalHoldings += balance;
            this.holders.Add(new HolderDto(account, holder, balance));
        }

        public CurrencyHoldingsDto Build(int cap)
        {
            this.holders.Sort((a, b) => b.Balance.CompareTo(a.Balance));
            var top = this.holders.Count > cap ? this.holders.GetRange(0, cap) : this.holders;
            return new CurrencyHoldingsDto(
                this.name,
                this.id,
                this.backed,
                this.accountsCounted,
                this.totalHoldings,
                top.ToArray());
        }
    }
}
