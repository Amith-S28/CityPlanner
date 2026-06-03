# 🏛️ AUOA — Autonomous Urban Optimization Agent

[![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)](https://fastapi.tiangolo.com)
[![DuckDB](https://img.shields.io/badge/DuckDB-FFF000?style=for-the-badge&logo=duckdb&logoColor=black)](https://duckdb.org)
[![Apache Arrow](https://img.shields.io/badge/Apache%20Arrow-EF9124?style=for-the-badge&logo=apachearrow&logoColor=white)](https://arrow.apache.org)
[![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)](https://react.dev)
[![Anime.js](https://img.shields.io/badge/Anime.js-FF4A5A?style=for-the-badge&logo=javascript&logoColor=white)](https://animejs.com)

**AUOA** is an end-to-end autonomous urban planner and spatial optimization engine. It combines a local LLM-powered planning agent with a GPU-optimized DuckDB Spatial compute engine to dynamically score, layout, and visualize 3D procedural cities based on natural-language desires.

---

## 🚀 Key Modules & Architecture

The project is structured as a modular pipeline across three computational phases and a real-time GPU-accelerated frontend:

```mermaid
graph TD
    A[Natural Language Prompt] --> B(Phase 1: Gemma AI Planner)
    B -->|Optimization Weights & Targets| C(Phase 3: FastAPI Gateway)
    C --> D(Phase 2: DuckDB Spatial Engine)
    D -->|Procedural Generator & Optimizer| E(Arrow IPC Zero-Copy Binary)
    E --> F[Vite + React Frontend]
    F -->|Real-time Deck.gl 3D render| G[GPU Map Canvas]
```

### 🧠 Phase 1: AI Planner (`phase1_agent/`)
Translates natural-language urban prompts (e.g., *"Design a dense commercial hub with high transit access but prioritize green spaces"*) into structured multi-objective optimization weights, target populations, and densities.
- **Under the hood**: Integrated with local LLMs (such as Gemma) via standard API client layers.

### ⚙️ Phase 2: GIS Compute Engine (`phase2_engine/`)
An in-process spatial database compute engine that reads environmental, infrastructure, and zoning data to output 3D parcel coords.
- **DuckDB + Spatial Extension**: Performs fast relational vector intersections.
- **PyArrow Wire Format**: Packs output datasets directly into Apache Arrow IPC stream chunks for zero-copy transmission.

### 🔌 Phase 3: Gateway API (`phase3_api/`)
A high-performance FastAPI web server exposing endpoints for initial city optimization, dynamic weighting recalculation (rescoring), and agent prompting.
- **FastAPI**: Ingests JSON optimization configs.
- **Arrow Streams**: Streams binary spatial payload arrays directly back to the client.

### 💻 3D Spatial Dashboard (`frontend/`)
A responsive, high-fidelity WebGL console showing the procedural city in 3D.
- **Deck.gl + Maplibre GL**: GPU-accelerated 3D polygon layers rendering real-time building heights, network grids, and land usage blocks.
- **Anime.js Animations**: Powering the custom loading screen, entrance layouts, chat bubbles, and slider counter interpolations.

---

## 📂 Project Directory Map

```text
auoa/
├── data/                      # Geographic sample datasets (Parquet, GeoJSON)
├── frontend/                  # WebGL 3D Dashboard (Vite + React)
│   ├── src/
│   │   ├── assets/            # Static assets
│   │   ├── components/        # React components (MapEngine, ControlPanel, Legend)
│   │   ├── services/          # API connector layer for FastAPI binary streams
│   │   ├── index.css          # Styling tokens
│   │   └── main.tsx           # Entry point
│   ├── package.json
│   └── vite.config.ts
├── phase1_agent/              # LLM agent prompts & connectors
├── phase2_engine/             # Spatial SQL builders, constraint schemas & DuckDB engine
├── phase3_api/                # FastAPI routers and JSON schemas
├── tests/                     # Backend pytest suite (api, engine, schemas)
├── pyproject.toml             # Python uv dependencies
└── uv.lock
```

---

## ✨ Premium UI Animations (Anime.js)

To deliver a high-quality dashboard experience, the user interface features custom animations built with **Anime.js**:

*   **Programmatic Slider Interpolation**: When the AI Planner updates objective weights, the sliders and percentage numbers smoothly count up or down using a cubic easing function rather than snapping instantly.
*   **Staggered Legend Mount**: On initial load, the Zoning & Network Legend slides in from the right margins, and each legend category fades and shifts leftward in a staggered sequence.
*   **AI Terminal Chat Bubbles**: Prompts and planning confirmations scale up and slide from the bottom with a spring elastic easing (`easeOutBack`) to emulate a natural chat stream.
*   **GIS Compute Loading Screen**: A full-screen dark overlay with a custom-designed double-ring SVG loader that rotates and pulses in opposite directions, reflecting live background database compute.

---

## 🛠️ Installation & Setup

### Prerequisites
- **Python 3.12**
- **Node.js** (v18+)
- **uv** (recommended Python dependency manager)

### 1. Run the Backend API
Navigate to the root directory, install dependencies, and start the FastAPI dev server:
```bash
# Sync python dependencies
uv sync --extra dev

# Run tests to verify the setup
uv run pytest tests/ -v

# Start the FastAPI server on http://localhost:8000
uv run uvicorn phase3_api.main:app --reload
```

### 2. Run the Frontend Dashboard
Navigate to the `frontend` folder, install npm packages, and launch Vite:
```bash
cd frontend

# Install Node modules
npm install

# Run the development server
npm run dev
```
Open `http://localhost:5173` in your browser to view the interactive map.

---

## 🧪 Running Tests
AUOA comes with comprehensive test suites checking SQL constraints, Arrow serialization, API contracts, and schema normalizations:
```bash
uv run pytest tests/ -v
```
