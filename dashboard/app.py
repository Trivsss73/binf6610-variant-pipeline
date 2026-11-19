#!/usr/bin/env python3
"""BINF6610 Assignment 10 — Dash dashboard for pipeline runs."""
import os
import sys
import sqlite3
from urllib.parse import parse_qs

import dash
from dash import dcc, html, Input, Output, State, ctx
import dash_ag_grid as dag
import pandas as pd
import plotly.express as px

DB = sys.argv[1]
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8050

app = dash.Dash(__name__, suppress_callback_exceptions=True)

app.layout = html.Div([
    dcc.Location(id="url"),
    html.Div(id="page-content")
])


def get_con():
    return sqlite3.connect(DB)


def classify_type(ref, alt):
    if "," in str(alt):
        return "multiallelic"
    if len(str(ref)) == 1 and len(str(alt)) == 1:
        return "SNP"
    return "indel"


def runs_page():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "db", "queries", "q1.sql")) as f:
        q1 = f.read()
    con = get_con()
    runs = pd.read_sql_query(q1, con)
    con.close()

    links = [html.Li(dcc.Link(rid, href=f"/results?run={rid}"))
             for rid in runs["run_id"]]

    return html.Div([
        html.H1("Pipeline Runs"),
        html.Ul(links),
        dag.AgGrid(
            id="runs-table",
            rowData=runs.to_dict("records"),
            columnDefs=[{"field": c} for c in runs.columns],
            columnSize="sizeToFit"
        )
    ])


def results_page(run_id):
    con = get_con()
    samples = pd.read_sql_query(
        "SELECT rs.sample_id, rs.condition, s.phenotype, s.is_synthetic_phenotype "
        "FROM run_samples rs LEFT JOIN samples s ON rs.sample_id = s.sample_id "
        "WHERE rs.run_id = ?", con, params=(run_id,))
    variants = pd.read_sql_query(
        "SELECT chrom, pos, ref, alt, qual, filter FROM variants WHERE run_id = ?",
        con, params=(run_id,))
    con.close()

    variants["type"] = [classify_type(r, a)
                        for r, a in zip(variants["ref"], variants["alt"])]

    # Plot 1: filter counts
    fc = variants["filter"].value_counts().reset_index()
    fc.columns = ["filter", "count"]
    fig_filter = px.bar(fc, x="filter", y="count",
                        title="How many sites passed, and why did the others fail?")

    # Plot 2: variant type counts
    tc = variants["type"].value_counts().reset_index()
    tc.columns = ["type", "count"]
    fig_type = px.bar(tc, x="type", y="count",
                      title="How many SNPs, indels and multiallelic sites?")

    # Plot 3: qual distribution
    fig_qual = px.histogram(variants, x="qual",
                            title="How confident are the calls?")

    all_data = variants.to_dict("records")
    sites_data = variants.drop(columns=["type"]).to_dict("records")

    return html.Div([
        dcc.Store(id="all-variants", data=all_data),
        html.H1(f"Results: {run_id}"),
        dcc.Link("Back to runs", href="/"),
        html.H2("Samples"),
        dag.AgGrid(
            id="samples-table",
            rowData=samples.to_dict("records"),
            columnDefs=[{"field": c} for c in samples.columns],
            columnSize="sizeToFit"),
        dcc.Graph(id="plot-filter", figure=fig_filter),
        dcc.Graph(id="plot-type", figure=fig_type),
        dcc.Graph(id="plot-qual", figure=fig_qual),
        html.H2("Sites"),
        dag.AgGrid(
            id="sites-table",
            rowData=sites_data,
            columnDefs=[{"field": c} for c in ["chrom", "pos", "ref", "alt", "qual", "filter"]],
            columnSize="sizeToFit")
    ])


@app.callback(
    Output("page-content", "children"),
    Input("url", "pathname"),
    Input("url", "search"))
def display_page(pathname, search):
    if pathname == "/results" and search:
        params = parse_qs(search.lstrip("?"))
        run_id = params.get("run", [None])[0]
        if run_id:
            return results_page(run_id)
    return runs_page()


@app.callback(
    Output("sites-table", "rowData"),
    Input("plot-filter", "clickData"),
    Input("plot-type", "clickData"),
    State("all-variants", "data"),
    prevent_initial_call=True)
def click_filter(filter_click, type_click, all_data):
    triggered = ctx.triggered_id
    df = pd.DataFrame(all_data)

    if triggered == "plot-filter" and filter_click:
        pt = filter_click["points"][0]
        value = pt.get("label") or pt.get("x")
        df = df[df["filter"] == value]
    elif triggered == "plot-type" and type_click:
        pt = type_click["points"][0]
        value = pt.get("label") or pt.get("x")
        df = df[df["type"] == value]

    return df.drop(columns=["type"]).to_dict("records")


if __name__ == "__main__":
    app.run(port=PORT, debug=True)
