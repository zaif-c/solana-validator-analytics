"""Build the v3 analysis table from the frozen Trillium files.

Reads data/raw/trillium/ (written by `src.fetch`) and writes, under
data/processed/v3/:

    panel.parquet        one row per (epoch, node), every listed node, with
                         `in_population` marking the v3 population (decision #24:
                         at least one leader slot that epoch). Rows outside it are
                         kept, flagged and set aside, never silently dropped.
    epochs.parquet       one row per epoch from /epoch_data (dates, network totals)
    checks/cleaning_ledger.csv   every conversion, merge or flag, with counts
    checks/value_map.csv         raw label -> cleaned label, with counts
    checks/node_links.csv        nodes whose history links >1 identity or vote account

Column definitions: docs/panel-dictionary.md. Cleaning rules (all from
docs/trillium-data-reference.md "Data traps"):
- null means unknown. Nothing is imputed; a null is never read as zero.
- sentinel strings ("", "Unknown (...)" client) become null, and are counted.
- skip rate is computed from leader slots and blocks produced (Trillium's string
  is rounded to 2 decimals); the string is kept for the consistency check.
- client family comes from the client *name* (codes are reused across names).
- networks are grouped by ASN number; the label is the ASN's most common org name.
- a node's history is linked through shared identities and vote accounts; null
  keys never link anything.

    python -m src.panel
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src import config

# Trillium field -> panel column. Only what v3 uses (+ identification and context).
FIELDS = {
    "identity_pubkey": "identity",
    "vote_account_pubkey": "vote_account",
    "name": "name",
    "activated_stake": "stake_sol",
    "stake_percentage": "stake_pct_trillium",
    "leader_slots": "leader_slots",
    "blocks_produced": "blocks_produced",
    "skip_rate": "skip_rate_trillium_str",
    "voted_slots": "voted_slots",
    "vote_credits": "vote_credits",
    "avg_credit_per_voted_slot": "credits_per_voted_slot_raw",
    "epoch_credits": "epoch_credits",
    "client_type": "client_type_raw",
    "version": "version",
    "continent": "continent",
    "country": "country",
    "region": "region",
    "metro": "metro",
    "city": "city",
    "asn": "asn",
    "asn_org": "asn_org",
    "provider": "provider",
}
STRING_COLS = ["identity", "vote_account", "name", "version", "continent", "country", "region",
               "metro", "city", "asn_org", "provider", "client_type_raw", "skip_rate_trillium_str"]
CLIENT_RE = re.compile(r"^\s*(?P<name>.*?)\s*\((?P<code>[^)]*)\)\s*$")


class Ledger:
    """Records every cleaning action with a count, so nothing changes silently."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, step: str, field: str, count: int, detail: str = "") -> None:
        if count:
            self.rows.append({"step": step, "field": field, "count": int(count), "detail": detail})

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=["step", "field", "count", "detail"])


# --- Reading -----------------------------------------------------------------------------
def available_epochs() -> list[int]:
    out = []
    for e in config.EPOCHS:
        if config.raw_path("validator_rewards", e).exists() and config.raw_path("epoch_data", e).exists():
            out.append(e)
    return out


def read_json(endpoint: str, epoch: int):
    with gzip.open(config.raw_path(endpoint, epoch), "rb") as fh:
        return json.loads(fh.read())


def read_rows(epochs: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rows with the fields v3 uses, plus a per-epoch table of each field's JSON types."""
    recs, types = [], []
    for e in epochs:
        tcount: dict[tuple, int] = Counter()
        for r in read_json("validator_rewards", e):
            rec = {col: r.get(src) for src, col in FIELDS.items()}
            rec["epoch"] = e
            recs.append(rec)
            for src in FIELDS:
                tcount[(src, type(r[src]).__name__ if src in r else "absent")] += 1
        types += [{"epoch": e, "field": f, "type": t, "rows": n} for (f, t), n in tcount.items()]
    df = pd.DataFrame.from_records(recs)
    for c in STRING_COLS:
        df[c] = df[c].astype("object")
    return df, pd.DataFrame(types)


def read_epochs(epochs: list[int]) -> pd.DataFrame:
    recs = []
    for e in epochs:
        d = read_json("epoch_data", e)
        recs.append({
            "epoch": e,
            "start_time": d.get("min_block_time_calendar"),
            "end_time": d.get("max_block_time_calendar"),
            "epoch_start_slot": d.get("epoch_start_slot"),
            "epoch_end_slot": d.get("epoch_end_slot"),
            "elapsed_minutes": d.get("elapsed_time_minutes"),
            "total_active_validators": d.get("total_active_validators"),
            "total_active_stake": d.get("total_active_stake"),
            "total_blocks_produced": d.get("total_blocks_produced"),
        })
    ep = pd.DataFrame(recs)
    ep["start_time"] = pd.to_datetime(ep["start_time"], utc=True)
    ep["end_time"] = pd.to_datetime(ep["end_time"], utc=True)
    ep["slots_in_epoch"] = ep["epoch_end_slot"] - ep["epoch_start_slot"] + 1
    ep["slot_target_ms"] = ep["epoch"].map(config.slot_target_ms)
    return ep


# --- Cleaning -------------------------------------------------------------------------------
def clean_strings(df: pd.DataFrame, led: Ledger) -> None:
    for c in STRING_COLS:
        s = df[c]
        led.add("strip whitespace", c, int(s.map(lambda v: isinstance(v, str) and v != v.strip()).sum()))
        stripped = s.map(lambda v: v.strip() if isinstance(v, str) else v)
        sentinel = stripped.map(lambda v: isinstance(v, str) and v in config.EMPTY_STRINGS)
        for val, n in Counter(stripped[sentinel]).items():
            led.add("sentinel -> null", c, n, f"value {val!r}")
        df[c] = stripped.mask(sentinel, None)


def parse_numbers(df: pd.DataFrame, led: Ledger) -> None:
    for c in ["stake_sol", "stake_pct_trillium", "leader_slots", "blocks_produced", "voted_slots",
              "vote_credits", "credits_per_voted_slot_raw", "epoch_credits", "asn"]:
        before = df[c].notna().sum()
        df[c] = pd.to_numeric(df[c], errors="coerce")
        led.add("unparseable number -> null", c, int(before - df[c].notna().sum()))
    # Counts must be whole numbers (decision #29); a fraction means the field changed meaning.
    for c in config.COUNT_FIELDS:
        x = df[c].astype("float")
        frac = x.notna() & (x != np.floor(x))
        led.add("whole-number check", c, int(frac.sum()), "non-integer values (stop if > 0)")
        if frac.any():
            bad = df.loc[frac, ["epoch", c]].head(5).to_dict("records")
            raise SystemExit(f"{c}: {int(frac.sum())} non-integer values, e.g. {bad}. A count field changed meaning. Stopping.")
        df[c] = df[c].astype("Int64")
    s = df["skip_rate_trillium_str"]
    df["skip_rate_trillium"] = pd.to_numeric(s, errors="coerce") / 100.0
    led.add("unparseable number -> null", "skip_rate", int(s.notna().sum() - df["skip_rate_trillium"].notna().sum()))


def clean_client(df: pd.DataFrame, led: Ledger) -> None:
    names, codes = [], []
    for v in df["client_type_raw"]:
        m = CLIENT_RE.match(v) if isinstance(v, str) else None
        if m:
            names.append(m["name"] or None)
            codes.append(None if m["code"].strip() in config.EMPTY_STRINGS else m["code"].strip())
        else:
            names.append(v if isinstance(v, str) else None)
            codes.append(None)
    df["client_name"] = pd.Series(names, index=df.index, dtype="object")
    df["client_code"] = pd.Series(codes, index=df.index, dtype="object")
    unknown = df["client_name"].isin(config.UNKNOWN_CLIENT_NAMES)
    for raw, n in Counter(df.loc[unknown, "client_type_raw"]).items():
        led.add("unknown client -> null", "client_name", n, f"value {raw!r}")
    df.loc[unknown, "client_name"] = None
    fam = df["client_name"].map(config.CLIENT_FAMILY)
    unmapped = df["client_name"].notna() & fam.isna()
    for name, n in Counter(df.loc[unmapped, "client_name"]).items():
        led.add("client name not in family map", "client_family", n, f"name {name!r}")
    df["client_family"] = fam.mask(unmapped, "unmapped")


def version_scheme(v) -> str | None:
    """Agave lineage uses majors 1-4 (1.18, 2.x, 3.x, 4.x). Firedancer lineage uses 0.x
    and, from 2026, calendar-style majors (26.8.x, 26.9.x, ...). Anything else is "other"."""
    if not isinstance(v, str) or not v:
        return None
    m = re.match(r"^v?(\d+)\.", v)
    if not m:
        return "other"
    major = int(m.group(1))
    if major == 0 or major >= 20:
        return "firedancer"
    return "agave" if major <= 4 else "other"


def canonical_labels(df: pd.DataFrame, col: str, key_fn, led: Ledger, step: str) -> pd.DataFrame:
    """Map each label to the most common spelling among labels sharing key_fn(label)."""
    counts = Counter(df[col].dropna())
    groups: dict[str, list[str]] = defaultdict(list)
    for label in counts:
        groups[key_fn(label)].append(label)
    mapping = {}
    for labels in groups.values():
        best = max(labels, key=lambda lab: (counts[lab], lab))
        for lab in labels:
            mapping[lab] = best
    changed = {k: v for k, v in mapping.items() if k != v}
    for k, v in changed.items():
        led.add(step, col, counts[k], f"{k!r} -> {v!r}")
    df[col] = df[col].map(lambda x: mapping.get(x, x) if isinstance(x, str) else x)
    return pd.DataFrame([{"field": col, "raw": k, "clean": v, "rows": counts[k]} for k, v in changed.items()])


def clean_labels(df: pd.DataFrame, led: Ledger) -> pd.DataFrame:
    maps = []
    # Countries: explicit alias table (not a spelling variant, so no automatic rule).
    for raw, canon in config.COUNTRY_ALIASES.items():
        n = int((df["country"] == raw).sum())
        led.add("country alias", "country", n, f"{raw!r} -> {canon!r}")
        if n:
            maps.append({"field": "country", "raw": raw, "clean": canon, "rows": n})
    df["country"] = df["country"].replace(config.COUNTRY_ALIASES)
    # Providers: spellings differing only by case/punctuation/spaces collapse to the most common.
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    maps.append(canonical_labels(df, "provider", norm, led, "provider spelling variant"))
    # ASN: grouped by number. Label = the ASN's most common org name across the window.
    lab = (df.dropna(subset=["asn", "asn_org"]).groupby("asn")["asn_org"]
           .agg(lambda s: Counter(s).most_common(1)[0][0]))
    df["asn_label"] = df["asn"].map(lab)
    multi = df.dropna(subset=["asn", "asn_org"]).groupby("asn")["asn_org"].nunique()
    led.add("ASN with several org names (grouped by number)", "asn_org", int((multi > 1).sum()),
            "label = most common org name per ASN")
    return pd.concat([m for m in maps if isinstance(m, pd.DataFrame) and len(m)] +
                     [pd.DataFrame([m for m in maps if isinstance(m, dict)])], ignore_index=True)


# --- Node identity ----------------------------------------------------------------------------
def link_nodes(df: pd.DataFrame, led: Ledger) -> tuple[pd.Series, pd.DataFrame]:
    """Union identities and vote accounts that ever appear on the same row.

    Null identities never link anything (they are keyed by their vote account alone).
    Returns node_id per row and a table of multi-key nodes. node_id is the node's
    earliest-seen vote account (ties broken by pubkey), so it is deterministic.
    """
    parent: dict[tuple, tuple] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    null_id = df["identity"].isna()
    led.add("null identity: node keyed by vote account only", "identity", int(null_id.sum()))
    for ident, vote in zip(df["identity"], df["vote_account"]):
        v = ("v", vote)
        find(v)
        if isinstance(ident, str):
            union(("i", ident), v)
    root = df["vote_account"].map(lambda v: find(("v", v)))
    first_seen = (df.assign(_root=root).sort_values(["epoch", "vote_account"])
                  .drop_duplicates("_root").set_index("_root")["vote_account"])
    node_id = root.map(first_seen)

    comp = defaultdict(lambda: {"identities": set(), "vote_accounts": set()})
    for nid, ident, vote in zip(node_id, df["identity"], df["vote_account"]):
        comp[nid]["vote_accounts"].add(vote)
        if isinstance(ident, str):
            comp[nid]["identities"].add(ident)
    links = pd.DataFrame([
        {"node_id": k, "n_identities": len(v["identities"]), "n_vote_accounts": len(v["vote_accounts"]),
         "n_keys": len(v["identities"]) + len(v["vote_accounts"]),
         "identities": " ".join(sorted(v["identities"])), "vote_accounts": " ".join(sorted(v["vote_accounts"]))}
        for k, v in comp.items() if len(v["identities"]) > 1 or len(v["vote_accounts"]) > 1
    ], columns=["node_id", "n_identities", "n_vote_accounts", "n_keys", "identities", "vote_accounts"])
    led.add("node history links several identities (identity rotation)", "node_id", int((links["n_identities"] > 1).sum()))
    led.add("node history links several vote accounts", "node_id", int((links["n_vote_accounts"] > 1).sum()))
    return node_id, links.sort_values("n_keys", ascending=False)


def collapse_to_nodes(df: pd.DataFrame, led: Ledger) -> pd.DataFrame:
    """One row per (epoch, node). If a node has several vote accounts in one epoch,
    stake is summed; every other field comes from its largest-stake vote account."""
    df = df.sort_values(["epoch", "node_id", "stake_sol", "vote_account"], ascending=[True, True, False, True])
    n_va = df.groupby(["epoch", "node_id"])["vote_account"].transform("size")
    stake = df.groupby(["epoch", "node_id"])["stake_sol"].transform("sum")
    led.add("several vote accounts in one epoch: stake summed, rest from largest", "stake_sol",
            int((n_va > 1).sum()), "rows involved")
    df = df.assign(n_vote_accounts=n_va, stake_sol=stake).drop_duplicates(["epoch", "node_id"], keep="first")
    return df


# --- Derived columns and flags ----------------------------------------------------------------
def voted_slots_factors(df: pd.DataFrame) -> dict[int, float]:
    """For each epoch in RESCALE_VOTED_SLOTS_EPOCHS, the factor by which voted_slots was
    undercounted for everyone. Per row, voted_slots / (vote_credits / 16) is ~1.0000 in a
    normal epoch (almost every vote earns the full 16 credits) and the same constant for
    every row in these epochs. Factor = that ratio's median in the epoch / its median in the
    nearest 5 clean epochs on each side."""
    ok = df["in_population"] & (df["voted_slots"] > 0) & (df["vote_credits"] > 0)
    r = (df.loc[ok, "voted_slots"].astype(float) / (df.loc[ok, "vote_credits"].astype(float) / config.TVC_MAX_CREDITS_PER_SLOT))
    med = r.groupby(df.loc[ok, "epoch"]).median()
    problem = set(config.RESCALE_VOTED_SLOTS_EPOCHS) | set(config.DROP_VOTED_SLOTS_EPOCHS)
    clean = med[~med.index.isin(problem)]
    out = {}
    for e in config.RESCALE_VOTED_SLOTS_EPOCHS:
        if e not in med.index:
            continue
        ref = clean.iloc[np.argsort(np.abs(clean.index.to_numpy() - e))[:10]]
        out[e] = float(med[e] / ref.median())
    return out


def ready_metric(df: pd.DataFrame, name: str, raw: pd.Series, ceiling: float, tolerance: float,
                 factors: dict[int, float], drop_epochs, led: Ledger) -> None:
    """Write `name` (analysis-ready), `name_raw` (untouched) and `name_source` (decision #29)."""
    raw = raw.astype("float")
    df[f"{name}_raw"] = raw
    val = raw.copy()
    src = pd.Series(np.where(raw.isna(), "missing", "raw"), index=df.index, dtype="object")
    f = df["epoch"].map(factors)
    resc = f.notna() & raw.notna()
    val[resc] = (raw / f)[resc] if name == "participation" else (raw * f)[resc]
    src[resc] = "rescaled"
    over = val > ceiling
    cap = over & (val <= tolerance)
    val[cap] = ceiling
    src[cap] = "capped"
    drop = (over & ~cap) | (df["epoch"].isin(drop_epochs) & raw.notna())
    if name == "participation":   # 0 voted slots while earning credits: the count is wrong
        drop |= (df["voted_slots"] == 0).fillna(False) & (df["vote_credits"] > 0).fillna(False)
    val[drop] = np.nan
    src[drop] = "dropped"
    df[name] = val
    df[f"{name}_source"] = src
    for s, n in src[df["in_population"]].value_counts().items():
        if s != "raw":
            led.add(f"analysis-ready value: {s}", name, int(n), "population rows")


def derive(df: pd.DataFrame, ep: pd.DataFrame, led: Ledger) -> tuple[pd.DataFrame, dict[int, float]]:
    df = df.merge(ep[["epoch", "slots_in_epoch", "slot_target_ms", "start_time"]], on="epoch",
                  how="left", validate="many_to_one")
    ls = df["leader_slots"].astype("float")
    bp = df["blocks_produced"].astype("float")
    df["skipped_slots"] = (df["leader_slots"] - df["blocks_produced"]).astype("Int64")
    df["skip_rate"] = np.where(ls > 0, 1 - bp / ls, np.nan)
    df["version_scheme"] = df["version"].map(version_scheme)

    # Population (decision #24)
    has_leader = df["leader_slots"].fillna(0) > 0
    staked = df["stake_sol"].fillna(0) > 0
    df["in_population"] = has_leader & staked
    df["population_reason"] = np.select(
        [df["in_population"], ~staked, ~has_leader],
        ["in population", "zero stake", "no leader slots"], default="other")
    for reason, n in df.loc[~df["in_population"], "population_reason"].value_counts().items():
        led.add("set aside (outside population)", "in_population", int(n), reason)

    # Vote metrics: analysis-ready value + raw + source (decision #29).
    factors = voted_slots_factors(df)
    for e, fct in factors.items():
        led.add("voted_slots rescale factor", "participation", 1, f"epoch {e}: x{fct:.4f}")
    ready_metric(df, "participation", df["voted_slots"].astype("float") / config.SLOTS_PER_EPOCH,
                 1.0, config.PARTICIPATION_TOLERANCE, factors, config.DROP_VOTED_SLOTS_EPOCHS, led)
    ready_metric(df, "credits_per_voted_slot", df.pop("credits_per_voted_slot_raw"),
                 config.TVC_MAX_CREDITS_PER_SLOT, config.CPVS_TOLERANCE, factors,
                 config.DROP_VOTED_SLOTS_EPOCHS, led)
    # Both metrics rest on the same voted_slots count: if either is impossible for a row
    # (e.g. 869 validators undercounted more than the epoch's factor), the count is wrong
    # for that row, so neither is usable.
    either = df["participation_source"].eq("dropped") | df["credits_per_voted_slot_source"].eq("dropped")
    for name in ("participation", "credits_per_voted_slot"):
        extra = either & df[f"{name}_raw"].notna() & ~df[f"{name}_source"].eq("dropped")
        df.loc[extra, name] = np.nan
        df.loc[extra, f"{name}_source"] = "dropped"
        n = int((extra & df["in_population"]).sum())
        if n:
            led.add("analysis-ready value: dropped (other voted_slots metric impossible)", name, n, "population rows")
    # Efficiency uses epoch_credits, the on-chain TVC-weighted credits (Trillium appendix).
    ready_metric(df, "vote_credit_efficiency", df["epoch_credits"].astype("float") / config.MAX_VOTE_CREDITS,
                 1.0, 1.0, {}, (), led)
    cut = (df["epoch_credits"].astype("float") < config.EPOCH_CREDITS_MIN_RATIO * df["vote_credits"].astype("float")).fillna(False)
    df["flag_epoch_credits_cut_short"] = cut
    df.loc[cut, "vote_credit_efficiency"] = np.nan
    df.loc[cut, "vote_credit_efficiency_source"] = "dropped"
    led.add("analysis-ready value: dropped (epoch_credits < 0.9 x vote_credits)", "vote_credit_efficiency",
            int((cut & df["in_population"]).sum()), "population rows")

    # Row flags on the raw values (never change values; the analysis-ready columns above
    # already account for them)
    df["flag_cpvs_over_16"] = df["credits_per_voted_slot_raw"] > config.TVC_MAX_CREDITS_PER_SLOT + 1e-9
    df["flag_participation_over_1"] = df["participation_raw"] > 1 + 1e-9
    df["flag_voted_slots_zero_with_credits"] = (df["voted_slots"] == 0) & (df["vote_credits"] > 0)
    df["flag_credits_over_max"] = df["epoch_credits"] > config.MAX_VOTE_CREDITS
    df["flag_voted_slots_bad"] = (df["flag_cpvs_over_16"].fillna(False) | df["flag_participation_over_1"].fillna(False)
                                  | df["flag_voted_slots_zero_with_credits"].fillna(False))
    df["flag_votes_missing_with_epoch_credits"] = df["voted_slots"].isna() & df["epoch_credits"].notna()
    df["flag_votes_missing"] = df["voted_slots"].isna() | df["vote_credits"].isna() | df["credits_per_voted_slot_raw"].isna()
    df["flag_stake_correction_period"] = df["epoch"].between(*config.STAKE_CORRECTION_PERIOD)
    df["flag_known_problem_epoch"] = df["epoch"].isin(config.KNOWN_PROBLEM_EPOCHS)
    df["flag_null_identity"] = df["identity"].isna()
    df["flag_multi_vote"] = df["n_vote_accounts"] > 1
    df["flag_version_family_mismatch"] = (
        df["version_scheme"].isin(["agave", "firedancer"]) & df["client_family"].isin(["Agave", "Firedancer"])
        & (df["version_scheme"].str.capitalize() != df["client_family"]))
    for c in [c for c in df.columns if c.startswith("flag_")]:
        df[c] = df[c].fillna(False).astype(bool)
        led.add("row flag", c, int(df[c].sum()))
    return df, factors


COLUMN_ORDER = [
    "epoch", "start_time", "node_id", "identity", "vote_account", "n_vote_accounts", "name",
    "in_population", "population_reason",
    "stake_sol", "stake_pct_trillium",
    "leader_slots", "blocks_produced", "skipped_slots", "skip_rate", "skip_rate_trillium",
    "voted_slots", "vote_credits", "epoch_credits",
    "participation", "participation_raw", "participation_source",
    "credits_per_voted_slot", "credits_per_voted_slot_raw", "credits_per_voted_slot_source",
    "vote_credit_efficiency", "vote_credit_efficiency_raw", "vote_credit_efficiency_source",
    "client_type_raw", "client_name", "client_code", "client_family", "version", "version_scheme",
    "continent", "country", "region", "metro", "city", "asn", "asn_label", "asn_org", "provider",
    "slots_in_epoch", "slot_target_ms",
]


def manifest_hash() -> str:
    p = config.manifest_path()
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


def write_parquet(df: pd.DataFrame, path, extra_meta: dict) -> None:
    table = pa.Table.from_pandas(df, preserve_index=False)
    meta = dict(table.schema.metadata or {})
    meta.update({
        b"trillium_attribution": b"Fueled By Trillium | Solana",
        b"trillium_license": b"CC BY 4.0",
        b"trillium_license_url": b"https://legacy.trillium.so/pages/trillium-api-documentation.html#license",
        b"credit": config.CREDIT_LINE.encode(),
        **{k.encode(): str(v).encode() for k, v in extra_meta.items()},
    })
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table.replace_schema_metadata(meta), path)


def build(epochs: list[int] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    epochs = epochs or available_epochs()
    if not epochs:
        raise SystemExit("No raw Trillium files. Run `python -m src.fetch` first.")
    led = Ledger()
    df, field_types = read_rows(epochs)
    led.add("read", "rows", len(df), f"{len(epochs)} epochs")
    dup = df.duplicated(["epoch", "vote_account"], keep=False)
    if dup.any():
        raise SystemExit(f"{int(dup.sum())} rows share (epoch, vote_account); the raw key is not unique. Stopping.")
    clean_strings(df, led)
    parse_numbers(df, led)
    clean_client(df, led)
    value_map = clean_labels(df, led)
    df["node_id"], links = link_nodes(df, led)
    n_before = len(df)
    df = collapse_to_nodes(df, led)
    led.add("collapse to one row per (epoch, node)", "rows", n_before - len(df), "rows merged")
    ep = read_epochs(epochs)
    df, factors = derive(df, ep, led)
    ep["voted_slots_rescale_factor"] = ep["epoch"].map(factors)
    df = df[COLUMN_ORDER + [c for c in df.columns if c.startswith("flag_")]]
    df = df.sort_values(["epoch", "node_id"]).reset_index(drop=True)
    assert not df.duplicated(["epoch", "node_id"]).any()
    led.add("panel", "rows", len(df), f"{int(df['in_population'].sum())} in population")

    meta = {"epochs": f"{min(epochs)}-{max(epochs)}", "n_epochs": len(epochs), "manifest_sha256": manifest_hash()}
    write_parquet(df, config.panel_path(), meta)
    write_parquet(ep, config.epochs_path(), meta)
    cd = config.checks_dir()
    cd.mkdir(parents=True, exist_ok=True)
    led.frame().to_csv(cd / "cleaning_ledger.csv", index=False)
    value_map.to_csv(cd / "value_map.csv", index=False)
    links.to_csv(cd / "node_links.csv", index=False)
    field_types.to_csv(cd / "field_types.csv", index=False)
    print(f"panel: {len(df):,} rows ({int(df['in_population'].sum()):,} in population), "
          f"{df['node_id'].nunique():,} nodes, epochs {min(epochs)}-{max(epochs)} ({len(epochs)}) -> {config.panel_path()}")
    return df, ep


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    return pd.read_parquet(config.panel_path()), pd.read_parquet(config.epochs_path())


if __name__ == "__main__":
    build()
