"""Collect exact Steam listings across all categories; never rewrite legacy exports."""

import argparse
from datetime import datetime
from math import isfinite
from pathlib import Path
import time

import pandas as pd

from portfolio_data import ROOT, HOLDINGS, PRICES, atomic_csv, load_holdings, load_prices, validate_holdings, validate_prices
from update_drop_cases import fetch_market_price

CATALOG = ["item_id", "category", "item_name", "market_hash_name"]


def catalog_template(holdings):
    result = holdings[["item_id", "category", "item_name"]].copy()
    result["market_hash_name"] = ""
    cases = result.category.eq("case")
    result.loc[cases, "market_hash_name"] = result.loc[cases, "item_name"].map(
        lambda n: n if n.endswith((" Case", " Terminal")) else n + " Case"
    )
    return result


def validate_catalog(catalog, holdings):
    if not set(CATALOG).issubset(catalog) or catalog.item_id.duplicated().any():
        raise ValueError("Catalog requires unique item_id and exact listing columns")
    validate_holdings(catalog.assign(quantity=0)[HOLDINGS])
    expected = holdings[["item_id", "category", "item_name"]]
    merged = expected.merge(catalog[CATALOG], on=["item_id", "category", "item_name"], how="left", validate="one_to_one")
    if not set(holdings.item_id).issubset(catalog.item_id):
        raise ValueError("Catalog must cover the current inventory; add and review new mappings")
    valid = merged.market_hash_name.map(lambda n: isinstance(n, str) and bool(n) and n == n.strip())
    if not valid.all() or merged.market_hash_name.duplicated().any():
        raise ValueError("Review every exact Steam market_hash_name; blanks and duplicate listings are rejected")
    return merged


def reviewed_catalog(catalog):
    """Validate draft rows too, but expose only exact, nonblank mappings."""
    if not set(CATALOG).issubset(catalog) or catalog.item_id.duplicated().any():
        raise ValueError("Catalog requires unique item_id and exact listing columns")
    validate_holdings(catalog.assign(quantity=0)[HOLDINGS])
    names = catalog.market_hash_name
    blank = names.isna() | names.eq("")
    mapped = catalog.loc[~blank].copy()
    validate_catalog(mapped, mapped.assign(quantity=0)[HOLDINGS])
    return mapped


def plan_catalog(root, holdings):
    """Extend the draft without changing reviewed or historical identities."""
    path = Path(root) / "data/processed/market_catalog.csv"
    template = catalog_template(holdings)
    if not path.exists():
        reviewed_catalog(template)
        return template, True
    catalog = pd.read_csv(path, keep_default_na=False)
    reviewed_catalog(catalog)
    new = template.loc[~template.item_id.isin(catalog.item_id)]
    result = pd.concat([catalog, new], ignore_index=True) if not new.empty else catalog.copy()
    # Only the existing deterministic case/terminal convention is automated.
    cases = template.loc[template.category.eq("case")].set_index("item_id").market_hash_name
    blank_cases = result.market_hash_name.eq("") & result.item_id.isin(cases.index)
    result.loc[blank_cases, "market_hash_name"] = result.loc[blank_cases, "item_id"].map(cases)
    reviewed_catalog(result)
    return result, not result.equals(catalog)


def collect(root=ROOT, environment="school", *, now=None, fetch=None, pause=time.sleep, clock=None):
    if environment not in ("school", "home"):
        raise ValueError("Unknown environment")
    now = pd.Timestamp(now if now is not None else datetime.now()).floor("s")
    if pd.isna(now) or now.tzinfo is not None:
        raise ValueError("Expected a local timezone-naive collection timestamp")
    holdings, _ = load_holdings(root)
    target = root / "data/processed/market_observations.csv"
    history = validate_prices(pd.read_csv(target)) if target.exists() else pd.DataFrame(columns=PRICES)
    rows, outcomes = [], {}
    if environment == "home":
        draft, changed = plan_catalog(root, holdings)
        mapped = reviewed_catalog(draft)
        catalog = holdings[HOLDINGS[:3]].merge(mapped[CATALOG], on=HOLDINGS[:3], validate="one_to_one")
        # Missing mappings are not requests, and are not failed Steam responses.
        outcomes = dict.fromkeys(holdings.item_id, "unmapped")
        if changed:
            atomic_csv(draft, root / "data/processed/market_catalog.csv")
        fetch = fetch or fetch_market_price
        for index, row in enumerate(catalog.itertuples(index=False)):
            price = fetch(row.market_hash_name)
            if price is not None and not isinstance(price, bool) and isfinite(price) and price >= 0:
                observed_at = pd.Timestamp(clock()).floor("s") if clock is not None else now
                if pd.isna(observed_at) or observed_at.tzinfo is not None or observed_at < now:
                    raise ValueError("Collection clock must be local, valid and monotonic from run start")
                rows.append(dict(date=observed_at, item_id=row.item_id, category=row.category, item_name=row.item_name,
                                 unit_price=price, source="steam", currency="EUR", date_estimated=False))
                outcomes[row.item_id] = "updated"
            else:
                outcomes[row.item_id] = "failed"
            if index + 1 < len(catalog):
                pause(2)
        if rows:
            combined = pd.concat([history, pd.DataFrame(rows)], ignore_index=True)
            # One observation per item/source/timestamp; same timestamp retries replace it.
            combined = validate_prices(combined).drop_duplicates(["date", "item_id", "source"], keep="last")
            atomic_csv(combined, target)
    report_at = pd.Timestamp(clock()).floor("s") if clock is not None else now
    prices = load_prices(root, holdings)
    prices = prices.loc[prices.date.le(report_at) & prices.unit_price.notna()]
    latest = prices.sort_values("date", kind="stable").drop_duplicates("item_id", keep="last")
    report = holdings.merge(latest[["item_id", "date", "unit_price"]], on="item_id", how="left")
    report["outcome"] = report.item_id.map(outcomes).astype("string").fillna("saved_price_only")
    report["age_days"] = (report_at - report.date).dt.total_seconds() / 86400
    print(report.to_string(index=False, na_rep="N/A"))
    for category, group in report.groupby("category"):
        print(f"{category}: {group.unit_price.notna().sum()}/{len(group)} priced; "
              f"{group.outcome.eq('failed').sum()} failed; {group.outcome.eq('unmapped').sum()} unmapped; "
              f"oldest price age={group.age_days.max()} days")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment", choices=["home", "school"])
    parser.add_argument("--init-catalog", action="store_true", help="Write a NEW catalog template; review non-case mappings")
    parser.add_argument("--sync-catalog", action="store_true", help="Extend catalog without collecting prices")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.init_catalog or args.sync_catalog:
        if args.environment != "home":
            parser.error("school is read-only")
        from collection_runtime import collection_lock
        path = args.root / "data/processed/market_catalog.csv"
        with collection_lock(args.root):
            if args.init_catalog and path.exists():
                parser.error("Catalog already exists; use --sync-catalog to extend it")
            holdings, imported = load_holdings(args.root)
            if not imported:
                parser.error("No inventory files imported; check --root")
            draft, changed = plan_catalog(args.root, holdings)
            if changed:
                atomic_csv(draft, path)
            pending = draft.loc[draft.item_id.isin(holdings.item_id) & draft.market_hash_name.eq("")]
            print(f"Unmapped current items: {len(pending)}")
            print(pending[["category", "item_name"]].to_string(index=False))
    else:
        if args.environment == "home":
            from collection_runtime import collection_lock
            with collection_lock(args.root):
                collect(args.root, environment=args.environment)
        else:
            collect(args.root, environment=args.environment)
