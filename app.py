import json
import folium
import networkx as nx
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="Surabaya Power Grid Bottleneck & Outage Simulator",
    layout="wide",
)


def _clean_voltage(val) -> str:
  if val is None or val == "" or val == "-":
    return "N/A"
  try:
    return str(int(float(val)))
  except (ValueError, TypeError):
    return str(val)


@st.cache_data
def load_grid_graph(path: str = "graph.json") -> nx.DiGraph:
  with open(path, "r", encoding="utf-8") as f:
    data = json.load(f)

  G = nx.DiGraph()
  for node in data.get("nodes", []):
    nid = node["id"]
    attrs = {k: v for k, v in node.items() if k != "id"}
    G.add_node(nid, **attrs)

  for edge in data.get("edges", []):
    u = edge["source"]
    v = edge["target"]
    cap = float(edge["capacity"])
    kind = edge.get("kind", "line")
    attrs = {
        k: v
        for k, v in edge.items()
        if k not in ("source", "target", "capacity", "kind")
    }
    G.add_edge(u, v, capacity=cap, kind=kind, **attrs)

  return G


@st.cache_data
def load_surabaya_geojson(path: str = "Surabaya.geojson") -> dict | None:
  try:
    with open(path, "r", encoding="utf-8") as f:
      return json.load(f)
  except FileNotFoundError:
    return None


def solve_grid_flow(
    G: nx.DiGraph,
    source: str = "S",
    sink: str = "T",
    demand_scale: float = 1.0,
    area_mode: str = "Full Study Region (Surabaya + Surrounding)",
    allowed_voltages: set[int] | None = None,
    disabled_nodes: set[str] | None = None,
    disabled_corridors: set[tuple[str, str]] | None = None,
):
  disabled_nodes = disabled_nodes or set()
  disabled_corridors = disabled_corridors or set()

  H = nx.DiGraph()
  for nid, attrs in G.nodes(data=True):
    if nid in disabled_nodes:
      continue
    if nid not in (source, sink) and area_mode == "Surabaya City Only":
      if attrs.get("role") == "load" and not attrs.get(
          "inside_surabaya", False
      ):
        continue
    H.add_node(nid, **attrs)

  total_demand = 0.0
  total_supply = 0.0

  for u, v, attrs in G.edges(data=True):
    if u not in H or v not in H:
      continue
    if (u, v) in disabled_corridors or (v, u) in disabled_corridors:
      continue

    kind = attrs.get("kind", "line")
    voltage = attrs.get("voltage_kv")
    if (
        allowed_voltages is not None
        and kind == "line"
        and voltage is not None
        and int(voltage) not in allowed_voltages
    ):
      continue

    cap = float(attrs.get("capacity", 0.0))
    if kind == "demand" and v == sink:
      cap *= demand_scale
      total_demand += cap
    elif kind in ("supply", "import") and u == source:
      total_supply += cap

    H.add_edge(
        u,
        v,
        capacity=cap,
        **{k: val for k, val in attrs.items() if k != "capacity"},
    )

  if source not in H or sink not in H:
    return {
        "graph": H,
        "max_flow": 0.0,
        "total_demand": total_demand,
        "total_supply": total_supply,
        "flow_dict": {},
        "min_cut_edges": [],
        "congested_lines": [],
    }

  flow_val, flow_dict = nx.maximum_flow(
      H,
      source,
      sink,
      capacity="capacity",
      flow_func=nx.algorithms.flow.edmonds_karp,
  )
  _, (reachable, non_reachable) = nx.minimum_cut(
      H,
      source,
      sink,
      capacity="capacity",
      flow_func=nx.algorithms.flow.edmonds_karp,
  )

  min_cut_edges = []
  congested_lines = []
  for u, v, attrs in H.edges(data=True):
    cap = attrs["capacity"]
    flw = flow_dict.get(u, {}).get(v, 0.0)
    kv_str = _clean_voltage(attrs.get("voltage_kv"))
    if u in reachable and v in non_reachable:
      min_cut_edges.append({
          "from_id": u,
          "to_id": v,
          "from_name": H.nodes[u].get("name", u),
          "to_name": H.nodes[v].get("name", v),
          "kind": attrs.get("kind", "line"),
          "voltage_kv": kv_str,
          "flow_mw": round(flw, 2),
          "capacity_mw": round(cap, 2),
      })
    if (
        attrs.get("kind") in ("line", "gen_link")
        and cap > 0
        and flw >= cap - 1e-9
    ):
      congested_lines.append({
          "from_id": u,
          "to_id": v,
          "from_name": H.nodes[u].get("name", u),
          "to_name": H.nodes[v].get("name", v),
          "kind": attrs.get("kind", "line"),
          "voltage_kv": kv_str,
          "flow_mw": round(flw, 2),
          "capacity_mw": round(cap, 2),
      })

  return {
      "graph": H,
      "max_flow": flow_val,
      "total_demand": total_demand,
      "total_supply": total_supply,
      "flow_dict": flow_dict,
      "min_cut_edges": min_cut_edges,
      "congested_lines": congested_lines,
  }


@st.cache_data
def compute_n1_vulnerability(
    _G: nx.DiGraph,
    demand_scale: float,
    area_mode: str,
    allowed_voltages: tuple[int, ...],
):
  base_res = solve_grid_flow(
      _G,
      demand_scale=demand_scale,
      area_mode=area_mode,
      allowed_voltages=set(allowed_voltages),
  )
  base_flow = base_res["max_flow"]
  rows = []

  for nid, attrs in _G.nodes(data=True):
    if nid in ("S", "T"):
      continue
    res = solve_grid_flow(
        _G,
        demand_scale=demand_scale,
        area_mode=area_mode,
        allowed_voltages=set(allowed_voltages),
        disabled_nodes={nid},
    )
    drop = max(0.0, base_flow - res["max_flow"])
    rows.append({
        "ID": nid,
        "Name": attrs.get("name", nid),
        "Role": attrs.get("role", ""),
        "Voltage (kV)": _clean_voltage(attrs.get("voltage_kv")),
        "Max Flow After Outage (MW)": round(res["max_flow"], 2),
        "Flow Drop (MW)": round(drop, 2),
    })

  df = pd.DataFrame(rows).sort_values(by="Flow Drop (MW)", ascending=False)
  return df


def build_grid_map(
    G_full: nx.DiGraph,
    scenario_res: dict,
    disabled_nodes: set[str],
    disabled_corridors: set[tuple[str, str]],
    surabaya_geojson: dict | None = None,
) -> folium.Map:
  H = scenario_res["graph"]
  flow_dict = scenario_res["flow_dict"]
  cut_pairs = {
      (item["from_id"], item["to_id"]) for item in scenario_res["min_cut_edges"]
  }

  m = folium.Map(
      location=[-7.275, 112.71], zoom_start=11, tiles="OpenStreetMap"
  )

  if surabaya_geojson:
    folium.GeoJson(
        surabaya_geojson,
        name="Surabaya City Boundary",
        style_function=lambda _: {
            "fillColor": "#3b82f6",
            "color": "#2563eb",
            "weight": 1.5,
            "fillOpacity": 0.05,
            "dashArray": "5, 5",
        },
    ).add_to(m)

  drawn_undirected = set()
  for u, v, attrs in G_full.edges(data=True):
    if u in ("S", "T") or v in ("S", "T"):
      continue
    if attrs.get("kind") not in ("line", "gen_link"):
      continue
    pair = tuple(sorted((u, v)))
    if pair in drawn_undirected:
      continue
    drawn_undirected.add(pair)

    u_attrs = G_full.nodes[u]
    v_attrs = G_full.nodes[v]
    if "lat" not in u_attrs or "lat" not in v_attrs:
      continue

    coords = [
        [u_attrs["lat"], u_attrs["lon"]],
        [v_attrs["lat"], v_attrs["lon"]],
    ]
    is_disabled = (
        u in disabled_nodes
        or v in disabled_nodes
        or (u, v) in disabled_corridors
        or (v, u) in disabled_corridors
        or not (H.has_edge(u, v) or H.has_edge(v, u))
    )

    if is_disabled:
      color = "#9ca3af"
      weight = 2
      opacity = 0.55
      dash = "6, 6"
      status = "DISABLED / INACTIVE"
      flw_display = "0.0 / 0.0 MW"
    else:
      cap_uv = H[u][v]["capacity"] if H.has_edge(u, v) else 0.0
      cap_vu = H[v][u]["capacity"] if H.has_edge(v, u) else 0.0
      flw_uv = flow_dict.get(u, {}).get(v, 0.0)
      flw_vu = flow_dict.get(v, {}).get(u, 0.0)

      if flw_uv >= flw_vu:
        active_flw, active_cap = flw_uv, cap_uv
        direction_str = (
            f"{u_attrs.get('name', u)} &rarr; {v_attrs.get('name', v)}"
        )
      else:
        active_flw, active_cap = flw_vu, cap_vu
        direction_str = (
            f"{v_attrs.get('name', v)} &rarr; {u_attrs.get('name', u)}"
        )

      util = (active_flw / active_cap) if active_cap > 0 else 0.0
      is_cut = (u, v) in cut_pairs or (v, u) in cut_pairs

      if is_cut:
        color = "#dc2626"
        weight = 5
        opacity = 0.95
        dash = None
        status = f"MIN-CUT BOTTLENECK ({direction_str})"
      elif util >= 0.999:
        color = "#ea580c"
        weight = 4.5
        opacity = 0.9
        dash = None
        status = f"CONGESTED 100% ({direction_str})"
      elif util >= 0.70:
        color = "#eab308"
        weight = 3.5
        opacity = 0.85
        dash = None
        status = f"HIGH LOAD {util*100:.0f}% ({direction_str})"
      else:
        color = "#2563eb"
        weight = 2.5
        opacity = 0.75
        dash = None
        status = f"NORMAL {util*100:.0f}%"

      flw_display = f"{active_flw:.1f} / {active_cap:.1f} MW"

    kv_display = _clean_voltage(attrs.get("voltage_kv"))
    popup_html = (
        f"<b>{u_attrs.get('name', u)} &harr; {v_attrs.get('name', v)}</b><br>"
        f"Voltage: {kv_display} kV | Status: <b>{status}</b><br>"
        f"Flow / Capacity: {flw_display}"
    )
    folium.PolyLine(
        locations=coords,
        color=color,
        weight=weight,
        opacity=opacity,
        dash_array=dash,
        popup=folium.Popup(popup_html, max_width=320),
    ).add_to(m)

  role_colors = {
      "source": "#16a34a",
      "load": "#1e293b",
      "relay": "#7c3aed",
      "boundary": "#d97706",
  }

  for nid, attrs in G_full.nodes(data=True):
    if nid in ("S", "T") or "lat" not in attrs:
      continue
    role = attrs.get("role", "load")
    is_off = nid in disabled_nodes or nid not in H
    fill_color = (
        "#dc2626" if nid in disabled_nodes else role_colors.get(role, "#334155")
    )
    radius = 8 if role in ("source", "boundary") else 6

    extra_info = ""
    if role == "source":
      extra_info = f"Capacity: {attrs.get('capacity_mw', '-')} MW"
    elif role == "load":
      extra_info = f"Base Demand: {attrs.get('demand_mw', '-')} MW"

    state_tag = " [DISABLED]" if nid in disabled_nodes else ""
    kv_display = _clean_voltage(attrs.get("voltage_kv"))
    popup_html = (
        f"<b>{attrs.get('name', nid)}{state_tag}</b><br>"
        f"ID: {nid} | Role: {role}<br>"
        f"Voltage: {kv_display} kV<br>"
        f"{extra_info}"
    )
    folium.CircleMarker(
        location=[attrs["lat"], attrs["lon"]],
        radius=radius,
        color="#ffffff" if not is_off else "#000000",
        weight=1.5,
        fill=True,
        fill_color=fill_color,
        fill_opacity=0.35 if is_off else 0.95,
        popup=folium.Popup(popup_html, max_width=280),
        tooltip=f"{attrs.get('name', nid)} ({role}){state_tag}",
    ).add_to(m)

  return m


# --- Main App ---
G = load_grid_graph("graph.json")
surabaya_geo = load_surabaya_geojson("Surabaya.geojson")

st.title("Surabaya Power Grid Bottleneck & Outage Simulator")
st.caption(
    "Max-Flow / Min-Cut analysis on the Surabaya-Gresik-Sidoarjo high-voltage"
    " transmission network"
)

st.sidebar.header("1. Network & Load Controls")
area_mode = st.sidebar.selectbox(
    "Demand Scope",
    ["Full Study Region (Surabaya + Surrounding)", "Surabaya City Only"],
)

voltage_options = [70, 150, 500]
selected_voltages = st.sidebar.multiselect(
    "Active Voltage Tiers (kV)",
    options=voltage_options,
    default=voltage_options,
)

demand_scale = st.sidebar.slider(
    "Demand Multiplier",
    min_value=0.3,
    max_value=2.0,
    value=1.0,
    step=0.05,
    help="Scales demand at all active load substations relative to baseline.",
)

st.sidebar.header("2. Outage Simulation (What-If)")
node_items = [
    (nid, f"{attrs.get('name', nid)} [{attrs.get('role', '')}] ({nid})")
    for nid, attrs in G.nodes(data=True)
    if nid not in ("S", "T")
]
node_items.sort(key=lambda x: x[1])
node_label_to_id = {label: nid for nid, label in node_items}

disabled_node_labels = st.sidebar.multiselect(
    "Disable Substations / Generators / Junctions",
    options=[label for _, label in node_items],
    default=[],
    help=(
        "Select one or more nodes to take offline and observe rerouting & flow"
        " loss."
    ),
)
disabled_nodes = {node_label_to_id[lbl] for lbl in disabled_node_labels}

corridor_items = []
seen_pairs = set()
for u, v, attrs in G.edges(data=True):
  if u in ("S", "T") or v in ("S", "T"):
    continue
  if attrs.get("kind") not in ("line", "gen_link"):
    continue
  pair = tuple(sorted((u, v)))
  if pair in seen_pairs:
    continue
  seen_pairs.add(pair)
  u_name = G.nodes[u].get("name", u)
  v_name = G.nodes[v].get("name", v)
  kv = _clean_voltage(attrs.get("voltage_kv"))
  cap = attrs.get("capacity", 0)
  label = f"{u_name} <-> {v_name} ({kv} kV, {cap:.0f} MW)"
  corridor_items.append((pair, label))

corridor_items.sort(key=lambda x: x[1])
corridor_label_to_pair = {label: pair for pair, label in corridor_items}

disabled_corridor_labels = st.sidebar.multiselect(
    "Disable Transmission Corridors",
    options=[label for _, label in corridor_items],
    default=[],
    help="Select one or more transmission lines to cut.",
)
disabled_corridors = {
    corridor_label_to_pair[lbl] for lbl in disabled_corridor_labels
}

baseline_res = solve_grid_flow(
    G,
    demand_scale=demand_scale,
    area_mode=area_mode,
    allowed_voltages=set(selected_voltages),
    disabled_nodes=set(),
    disabled_corridors=set(),
)

scenario_res = solve_grid_flow(
    G,
    demand_scale=demand_scale,
    area_mode=area_mode,
    allowed_voltages=set(selected_voltages),
    disabled_nodes=disabled_nodes,
    disabled_corridors=disabled_corridors,
)

base_flow = baseline_res["max_flow"]
curr_flow = scenario_res["max_flow"]
flow_delta = curr_flow - base_flow
total_demand = scenario_res["total_demand"]
unmet_demand = max(0.0, total_demand - curr_flow)
base_unmet = max(0.0, baseline_res["total_demand"] - base_flow)
unmet_delta = unmet_demand - base_unmet
served_pct = (100.0 * curr_flow / total_demand) if total_demand > 0 else 0.0

col1, col2, col3, col4 = st.columns(4)
col1.metric(
    "Max Deliverable Flow",
    f"{curr_flow:,.1f} MW",
    delta=(
        f"{flow_delta:+,.1f} MW vs no-outage"
        if (disabled_nodes or disabled_corridors)
        else None
    ),
)
col2.metric(
    "Total Active Demand",
    f"{total_demand:,.1f} MW",
    delta=f"{served_pct:.1f}% served",
    delta_color="off",
)
col3.metric(
    "Unmet Demand",
    f"{unmet_demand:,.1f} MW",
    delta=(
        f"{unmet_delta:+,.1f} MW"
        if (disabled_nodes or disabled_corridors)
        else None
    ),
    delta_color="inverse",
)
col4.metric(
    "Min-Cut Bottleneck Edges",
    f"{len(scenario_res['min_cut_edges'])}",
    delta=f"{len(scenario_res['congested_lines'])} lines at 100%",
    delta_color="off",
)

st.subheader("Interactive Grid Flow & Bottleneck Map")
st.markdown(
    "**Legend:** &nbsp;"
    "🔴 **Red (thick):** Min-Cut Bottleneck &nbsp;|&nbsp;"
    "🟠 **Orange:** 100% Congested Line &nbsp;|&nbsp;"
    "🟡 **Yellow:** 70–99% Loaded &nbsp;|&nbsp;"
    "🔵 **Blue:** Normal (<70%) &nbsp;|&nbsp;"
    "⚪ **Dashed Grey:** Disabled / Outage"
)

grid_map = build_grid_map(
    G,
    scenario_res,
    disabled_nodes=disabled_nodes,
    disabled_corridors=disabled_corridors,
    surabaya_geojson=surabaya_geo,
)
st_folium(grid_map, width=None, height=540, returned_objects=[])

tab1, tab2, tab3 = st.tabs([
    "Minimum Cut Bottlenecks",
    "Congested Lines (100% Utilization)",
    "Top N-1 Vulnerable Substations",
])

with tab1:
  if scenario_res["min_cut_edges"]:
    st.dataframe(
        pd.DataFrame(scenario_res["min_cut_edges"]),
        width="stretch",
        hide_index=True,
    )
  else:
    st.info("No active min-cut bottleneck edges for the current filter.")

with tab2:
  if scenario_res["congested_lines"]:
    st.dataframe(
        pd.DataFrame(scenario_res["congested_lines"]),
        width="stretch",
        hide_index=True,
    )
  else:
    st.info("No transmission lines are at 100% capacity under this scenario.")

with tab3:
  st.caption(
      "Impact of disabling each single node (N-1 contingency) under the"
      " current demand multiplier and voltage filter:"
  )
  vuln_df = compute_n1_vulnerability(
      G,
      demand_scale=demand_scale,
      area_mode=area_mode,
      allowed_voltages=tuple(sorted(selected_voltages)),
  )
  st.dataframe(vuln_df.head(15), width="stretch", hide_index=True)