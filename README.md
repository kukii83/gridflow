# GRIDFLOW

Group 5 Members:

- Maulana Anugra Putra / 5025251159 (kukii83)

- I Gusti Agung Candra Nugraha / 5025251169 (candranugraha576)

- Hussein Mohammad Mahsun / 5025251170 (TheDelightOFice)

## Problem statement
The high-voltage grid around Surabaya imports most of its power from plants outside the city (e.g. Gresik).
Limited line capacities create hidden bottlenecks, and some substations are single points of failure.
The tool is for grid reliability planners and students. A spreadsheet lists capacities per line or substation but cannot
tell how parallel multi-hop paths share load, which set of lines caps total delivery, or how one outage cascades.
Max flow / min cut answers these.

## Data explanation
- **Source:** Indonesia Power Map (`existing_substations.geojson`, `existing_generators.geojson`, `existing_transmission.geojson`;
  derived from RUPTL 2025–2034 and OpenStreetMap geometry). Link and licence: [add from the site].
  Surabaya boundary (`data/Surabaya.geojson`): OpenStreetMap, ODbL.
- **Size / format:** nationwide GeoJSON: 1,158 substations, 3,199 generators, 1,947 lines. Study area = 30 km around Surabaya (+15 km ring for boundary nodes).
- **Fields used:** substation voltage, `capacity_mva`; generator `capacity_mw`, role, isolated flag; line `voltage_kv`, `circuits`, endpoints, geometry.
- **Cleaning** (`scripts/build_grid_graph.py`): spatial filter; keep utility-scale (≥20 MW), grid-connected generators; snap line ends to the nearest
  substation (500 m, then name match, else a junction node); merge duplicate parallel records; link generators without lines to the nearest substation;
  boundary nodes feed the super-source with the capacity of the lines crossing the study-area border; drop components disconnected from the main grid.
- **Assumptions (not in the data, edit at the top of the script):** line rating per circuit (MW) by voltage: 70 kV = 60, 150 kV = 200, 275 kV = 700, 500 kV = 1500
  [replace with a cited source]; demand = transformer MVA × 0.5. Results are transfer-capacity estimates, not AC load-flow.

## How the graph is implemented
- **Vertices:** substations, plants, line junctions, boundary (import) nodes, plus super-source **S** and super-sink **T**.
- **Edges:** each line = two directed edges, capacity = circuits × rating (MW). S → plant (MW) and S → boundary node (capacity of its lines);
  load substation → T (demand). Directed, weighted.
- **Data structure:** `networkx.DiGraph` for storage; the solver (`gridflow/flow.py`) uses its own array-based residual graph.
- **Algorithms and complexity:** Dinic max flow O(V²E); min cut by BFS on the residual graph O(V+E); islanding by connected components O(V+E);
  N-1 ranking = one max flow per removed element. Validated against `networkx.maximum_flow` (`pytest`).

## How to run 

Download the files: `app.py` `graph.json` `Surabaya.geojson` `requirements.txt` and place them in one folder.

then run: 
```powershell
py -m pip install -r requirements.txt
py -m streamlit run app.py
```
