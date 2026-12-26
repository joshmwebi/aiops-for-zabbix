# The asset_registry seed

`gold_allocation_usage` compares who a machine is assigned to with whether it
is used. The assignment half comes from a dbt seed,
`dbt/seeds/asset_registry.csv`.

## Setup

A real registry contains people's names, so that path is gitignored. dbt will
not parse without the file, so copy the synthetic example first:

```bash
mkdir -p dbt/seeds
cp dbt/examples/asset_registry.csv dbt/seeds/
```

The example uses made-up hosts and the documentation address range
(192.0.2.0/24). To use your own registry, keep the same header:

```
host,ip_address,registry_in_use,node,asset_type,purpose,asset_user,manager,os
```

Before committing anything, confirm your file is ignored:

```bash
git check-ignore -v dbt/seeds/asset_registry.csv
```

## Keeping it current

Update the CSV and run `python scripts/dbt.py build`; dbt reloads seeds as
part of a build. `registry_stale_marked_free` rows in `gold_allocation_usage`
show where the registry has drifted from reality.

## Why a seed and not an extractor

A seed suits an inventory that changes infrequently. If changes are frequent, an API
extractor can replace the seed as another bronze source (ADR-001).
