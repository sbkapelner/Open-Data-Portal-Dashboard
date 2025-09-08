
import json
import re
from pathlib import Path
from typing import List, Dict, Any

import pandas as pd
import streamlit as st
import altair as alt


st.set_page_config(page_title="USPTO OA Dashboard", layout="wide")

st.title("USPTO Office Actions: Prototype Analytics Dashboard")
st.caption("Data from USPTO Open Data Portal and Google Patents Public Datasets")

# --- Load Data ---
def load_json_records(source_path: str) -> List[Dict[str, Any]]:
    p = Path(source_path)
    if not p.exists():
        return []
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)

st.sidebar.header("Data")
default_path = "final_with_allowable_subject_matter.json"
use_default = Path(default_path).exists()
data_choice = st.sidebar.radio("Choose data source", [f"Use {default_path}", "Upload JSON"], index=0)

records: List[Dict[str, Any]] = []
if data_choice.startswith("Use"):
    records = load_json_records(default_path)
    if not records:
        st.warning(f"Default file '{default_path}' not found or empty. Upload a JSON instead.")
        up = st.sidebar.file_uploader("Upload the JSON exported from your pipeline", type=["json"])
        if up is not None:
            records = json.load(up)
else:
    up = st.sidebar.file_uploader("Upload the JSON exported from your pipeline", type=["json"])
    if up is not None:
        records = json.load(up)

if not records:
    st.info("Load a JSON file to begin. Expected shape: list of application records, each with an 'office_actions' array.")
    st.stop()

# --- Normalize ---
def parse_examiner_from_text(txt: str) -> str:
    # Try to extract examiner line like: "EXAMINER ART UNIT ..." or "Examiner ..."
    # Common patterns observed: "EXAMINER  ART UNIT", "/BEHRANG BADII/ Primary Examiner, Art Unit 3665"
    # Heuristic 1: Look for 'EXAMINER' followed by uppercase name, then art unit digits.
    m = re.search(r"EXAMINER\s+([A-Z ,.'/-]+?)\s+\d{3,4}", txt)
    if m:
        name = m.group(1).strip(" /,-")
        return " ".join(name.split())

    # Heuristic 2: "/LAST FIRST/ Primary Examiner, Art Unit 3665"
    m = re.search(r"/\s*([A-Z][A-Z]+(?:\s+[A-Z][A-Z]+)+)\s*/\s*Primary Examiner", txt)
    if m:
        return " ".join(m.group(1).title().split())

    # Heuristic 3: "Primary Examiner, Art Unit 3665" with name earlier on the line
    m = re.search(r"([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)+).{0,50}Art Unit\s+\d{3,4}", txt)
    if m:
        return m.group(1).strip()

    return "Unknown"

def extract_rejection_flags(txt: str) -> List[str]:
    # Find common statutes; treat pre-AIA forms too.
    flags = set()
    # 101, 102, 103, 112(a/b/f) etc.
    if re.search(r"\b101\b", txt): flags.add("101")
    # 102: include pre-AIA 102 (a)-(g)
    if re.search(r"\b102\b|\b102\([a-g]\)", txt): flags.add("102")
    if re.search(r"\b103\b", txt): flags.add("103")
    # 112 variants
    if re.search(r"\b112\b", txt): flags.add("112")
    if re.search(r"\b112\(\s*a\s*\)", txt, re.I): flags.add("112(a)")
    if re.search(r"\b112\(\s*b\s*\)", txt, re.I): flags.add("112(b)")
    if re.search(r"\b112\(\s*f\s*\)|means[- ]for", txt, re.I): flags.add("112(f)")
    # Double patenting
    if re.search(r"double\s+patenting", txt, re.I):
        if re.search(r"statutory", txt, re.I): flags.add("DP (statutory)")
        if re.search(r"non[- ]statutory|obviousness[- ]type", txt, re.I): flags.add("DP (OTDP)")
        if not any(f.startswith("DP") for f in flags): flags.add("DP")
    return sorted(flags)

rows = []
for rec in records:
    base = {
        "publication_number": rec.get("publication_number"),
        "application_number": rec.get("application_number"),
        "filing_date": rec.get("filing_date"),
        "assignee": rec.get("f0_") or rec.get("assignee") or None,
        "title": rec.get("text") or rec.get("title") or None,
        "cpc": rec.get("code") or None,
        "art_unit": rec.get("art_unit"),
    }
    oas = rec.get("office_actions", []) or []
    for oa in oas:
        txt = oa.get("text", "") or ""
        examiner = rec.get("name") or parse_examiner_from_text(txt)
        allow = oa.get("allowable_subject_matter")
        allow_flag = None
        if isinstance(allow, str):
            allow_flag = (allow.strip().lower() == "yes")
        elif isinstance(allow, bool):
            allow_flag = allow
        # Known document codes: NOA, NOA.APP, CTNF (non-final), CTFR (final), INTV.SUM.APP, etc.
        rows.append({
            **base,
            "document_identifier": oa.get("document_identifier"),
            "document_code": oa.get("document_code"),
            "description": oa.get("description"),
            "official_date": oa.get("official_date"),
            "bytes": oa.get("bytes"),
            "examiner": examiner,
            "unique_rejection_types": oa.get("unique_rejection_types") or [],
            "allowable_subject_matter": allow_flag,
            "rej_flags_from_text": extract_rejection_flags(txt),
        })

df = pd.DataFrame(rows)

# Parse dates
if "official_date" in df.columns:
    df["official_date"] = pd.to_datetime(df["official_date"], errors="coerce")
if "filing_date" in df.columns:
    # filing_date often YYYYMMDD
    df["filing_date"] = pd.to_datetime(df["filing_date"], errors="coerce", format="%Y%m%d")

if df.empty:
    st.warning("No office actions found in the JSON.")
    st.stop()

# --- Derived columns ---

def rejection_types_union(row):
    """Use ONLY the JSON-provided tags (unique_rejection_types). No text parsing."""
    provided = row.get("unique_rejection_types") or []
    seen = set()
    out = []
    for t in provided:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out

df["rejection_types"] = df.apply(rejection_types_union, axis=1)
df["has_allowable"] = df["allowable_subject_matter"].fillna(False)

# Friendly code buckets
code_map = {
    "NOA": "Notice of Allowance",
    "NOA.APP": "Notice of Allowability",
    "CTNF": "Non-Final OA",
    "CTFR": "Final OA",
}
df["doc_label"] = df["document_code"].map(code_map).fillna(df["document_code"].fillna("Other"))

# --- Filters ---
st.sidebar.header("Filters")
art_units = sorted(x for x in df["art_unit"].dropna().astype(str).unique())
exam_names = sorted(x for x in df["examiner"].dropna().astype(str).unique())
cpc_list = sorted(x for x in df["cpc"].dropna().astype(str).unique())

sel_au = st.sidebar.multiselect("Art Unit(s)", art_units, default=[])
sel_ex = st.sidebar.multiselect("Examiner(s)", exam_names, default=[])
sel_cpc = st.sidebar.multiselect("CPC code(s)", cpc_list, default=[])
app_filter = st.sidebar.text_input("Application # (contains)", "")
pub_filter = st.sidebar.text_input("Publication # (contains)", "")

mask = pd.Series([True]*len(df))
if sel_au:
    mask &= df["art_unit"].astype(str).isin(sel_au)
if sel_ex:
    mask &= df["examiner"].astype(str).isin(sel_ex)
if sel_cpc:
    mask &= df["cpc"].astype(str).isin(sel_cpc)
if app_filter:
    mask &= df["application_number"].astype(str).str.contains(app_filter, case=False, na=False)
if pub_filter:
    mask &= df["publication_number"].astype(str).str.contains(pub_filter, case=False, na=False)

subset = df[mask].copy()

# --- Rejection Types Chart (single selection) ---
st.subheader("Rejection Types (by single Examiner or Art Unit)")

col_scope, col_value = st.columns([1, 2])
with col_scope:
    scope_choice = st.radio("Scope", ["Examiner", "Art Unit"], horizontal=True)
with col_value:
    if scope_choice == "Examiner":
        exam_list = [""] + sorted(x for x in subset["examiner"].dropna().astype(str).unique())
        default_index = exam_list.index("Ballard Kimberly") if "Ballard Kimberly" in exam_list else 0
        one_value = st.selectbox("Select an Examiner", exam_list, index=default_index)
    else:
        one_value = st.selectbox("Select an Art Unit", [""] + sorted(x for x in subset["art_unit"].dropna().astype(str).unique()))

if one_value:
    if scope_choice == "Examiner":
        scoped = subset[subset["examiner"].astype(str) == one_value]
        title_scope = f"Examiner: {one_value}"
    else:
        scoped = subset[subset["art_unit"].astype(str) == one_value]
        title_scope = f"Art Unit: {one_value}"

    rej = scoped.explode("rejection_types")
    rej = rej[rej["rejection_types"].notna() & (rej["rejection_types"] != "")]
    summary = rej.groupby("rejection_types").size().reset_index(name="count").sort_values("count", ascending=False)

    if summary.empty:
        st.info(f"No rejection types for {title_scope}.")
    else:
        chart = (
            alt.Chart(summary)
            .mark_bar()
            .encode(
                x=alt.X("count:Q", title="Count", axis=alt.Axis(format="d")),  # whole number ticks
                y=alt.Y("rejection_types:N", sort='-x', title="Rejection Type"),
                color=alt.Color("rejection_types:N", legend=None),             # color bars by type
                tooltip=["rejection_types", "count"],
            )
            .properties(height=350, title=f"Rejection Types for {title_scope}")
        )
        st.altair_chart(chart, use_container_width=True)
else:
    st.info("Choose a single Examiner or Art Unit to view the rejection-type breakdown.")



# 4) Table: raw data
st.subheader("Raw Data")

def first_non_null(s: pd.Series):
    s = s.dropna()
    return s.iloc[0] if len(s) else None

def union_tags(series: pd.Series):
    out = set()
    for xs in series:
        if isinstance(xs, list):
            out.update(xs)
    return sorted(out)

def pretty_check(v: bool) -> str:
    return "✅" if bool(v) else ""

table_df = subset.copy()

merged = (
    table_df
    .groupby(["publication_number", "application_number"], dropna=False)
    .agg({
        "filing_date": first_non_null,
        "examiner": first_non_null,
        "art_unit": first_non_null,
        "assignee": first_non_null,
        "title": first_non_null,
        "cpc": first_non_null,
        "rejection_types": union_tags,   # directly union JSON tags
        "has_allowable": "any",
    })
    .reset_index()
)


# Build display columns
merged["Rejections"] = merged["rejection_types"].apply(lambda xs: ", ".join(xs) if isinstance(xs, list) else "")
merged["Allowable"] = merged["has_allowable"].apply(pretty_check)

display_cols = {
    "publication_number": "Publication #",
    "application_number": "Application #",
    "filing_date": "Filing Date",
    "examiner": "Examiner",
    "art_unit": "Art Unit",
    "assignee": "Assignee",
    "title": "Title",
    "cpc": "CPC",
    "Rejections": "Rejections",
    "Allowable": "Allowable Subject Matter",
}

ordered = [c for c in display_cols.keys() if c in merged.columns]
table_out = merged[ordered].rename(columns=display_cols)

st.dataframe(
    table_out
        .sort_values(["Art Unit", "Examiner", "Filing Date"], na_position="last")
        .reset_index(drop=True)
)
