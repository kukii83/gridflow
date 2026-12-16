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

## Test Cases

### 1. Baseline Max-Flow & Min-Cut
* **Setup:** Full study region, all voltage tiers (`70`, `150`, `500` kV), demand multiplier `1.00`, no disabled nodes or corridors.
* **Expected Result:** Max deliverable flow is `2,451.2` MW against `3,475.0` MW total demand (`70.5%` served), with `11` min-cut bottleneck edges and `8` lines at `100%` utilization.
<img width="1849" height="862" alt="image" src="https://github.com/user-attachments/assets/ac038d43-689c-41a3-a15b-49c7d55e773e" />


### 2. Single Substation Outage ($N-1$)
* **Setup:** Disable `GITET Gresik [relay] (GI-0eb824578a)` with demand multiplier `1.00` and all voltage tiers active.
* **Expected Result:** Max flow drops by `676.0` MW (to `1,775.2` MW), unmet demand rises by `+676.0` MW, the node appears disabled on the map, and min-cut edges shift.
<img width="1498" height="799" alt="image" src="https://github.com/user-attachments/assets/9621e09a-387f-46d8-8db0-c4d6d6d72db0" />


### 3. Transmission Corridor Outage
* **Setup:** Disable an active transmission corridor (e.g., `GITET Gresik <-> GITET Krian`) with no disabled nodes.
* **Expected Result:** The selected corridor renders as dashed grey (`DISABLED / INACTIVE`), flow reroutes along remaining paths, and max flow stays unchanged or drops if cut capacity decreases.
<img width="1851" height="871" alt="image" src="https://github.com/user-attachments/assets/01f55ce1-7987-46ee-a9b7-2b53730da72a" />


### 4. Demand Surge Stress Test
* **Setup:** Keep outages empty and set **Demand Multiplier** to `1.50`.
* **Expected Result:** Total active demand scales `1.5x` (`5,212.5` MW) while max flow stays capped by network bottlenecks, increasing unmet demand and line loading.
<img width="1867" height="865" alt="image" src="https://github.com/user-attachments/assets/e3a5b9cc-c238-4e13-908c-be0c246dc43f" />

---
### AI Usage Disclosure 
https://share.gemini.google/6LMGldbO0S4Y

https://claude.ai/chat/a7ba1181-3d19-4348-8002-b194e1fe31f8
