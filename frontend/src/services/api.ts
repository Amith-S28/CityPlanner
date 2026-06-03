import { tableFromIPC, Table } from 'apache-arrow';

// Configurable via Vite env variable; falls back to direct localhost.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

export interface OptimizationWeights {
  w_air_quality: number;
  w_solar_irradiance: number;
  w_wind_comfort: number;
  w_sewage_capacity: number;
  w_water_pressure: number;
  w_electricity_availability: number;
  w_telecom_coverage: number;
  w_hospital_access: number;
  w_fire_station_access: number;
  w_noise_comfort: number;
  w_walkability: number;
  w_transit: number;
  w_road_density: number;
  w_green_coverage: number;
  w_floor_area_ratio: number;
}

export interface AgentResponse {
  weights: OptimizationWeights;
  target_population: number;
  target_density: number;
}

// Default weights to initialize the panel
export const DEFAULT_WEIGHTS: OptimizationWeights = {
  w_air_quality: 0.05,
  w_solar_irradiance: 0.05,
  w_wind_comfort: 0.03,
  w_sewage_capacity: 0.07,
  w_water_pressure: 0.05,
  w_electricity_availability: 0.08,
  w_telecom_coverage: 0.05,
  w_hospital_access: 0.10,
  w_fire_station_access: 0.07,
  w_noise_comfort: 0.05,
  w_walkability: 0.12,
  w_transit: 0.10,
  w_road_density: 0.04,
  w_green_coverage: 0.08,
  w_floor_area_ratio: 0.06
};

export interface RescoreRequest {
  weights: OptimizationWeights;
  top_k_results?: number;
  bbox?: {
    min_lon: number;
    min_lat: number;
    max_lon: number;
    max_lat: number;
  };
}

/**
 * Sends the RegionConfig (or RescoreRequest) to the FastAPI backend and
 * decodes the binary Arrow IPC stream directly into an Apache Arrow Table.
 */
export async function rescoreOptimization(weights: Partial<OptimizationWeights>): Promise<Table> {
  const payload = { weights };

  const response = await fetch(`${API_BASE_URL}/optimize/rescore`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });

  if (!response.ok) {
    const errorBody = await response.text();
    throw new Error(`Rescore failed: ${errorBody}`);
  }

  const arrayBuffer = await response.arrayBuffer();
  const table = tableFromIPC(new Uint8Array(arrayBuffer));
  return table;
}

export async function initialOptimize(
  weights: OptimizationWeights,
  gridWidth: number,
  gridHeight: number,
  topK: number = 50000,
  targetPopulation: number = 100000,
  targetDensity: number = 0.5,
  prompt?: string,
  resolutionM: number = 50.0
): Promise<Table> {
  const payload = {
    region_name: "AUOA Abstract City Workspace",
    grid_dimensions: {
      width_km: gridWidth,
      height_km: gridHeight,
      resolution_m: resolutionM,
      target_population: targetPopulation,
      target_density: targetDensity,
      prompt: prompt
    },
    weights: weights,
    constraints: {
      max_flood_risk: 3,
      max_seismic_zone: 3,
      min_sewage_capacity_liters_day: 0.1,
      max_grid_load_pct: 95.0,
      exclude_heritage: false
    },
    top_k_results: topK
  };

  const response = await fetch(`${API_BASE_URL}/optimize`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Accept': 'application/vnd.apache.arrow.stream',
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(`API Error: ${response.status} ${response.statusText}`);
  }

  if (!response.body) {
    throw new Error("No response body returned from API");
  }

  const table = await tableFromIPC(response);
  return table;
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export async function promptAgent(prompt: string, history?: ChatMessage[]): Promise<AgentResponse> {
  const response = await fetch(`${API_BASE_URL}/agent/prompt`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, history: history || [] })
  });

  if (!response.ok) {
    const errorBody = await response.text();
    throw new Error(`Agent prompt failed: ${errorBody}`);
  }

  return await response.json() as AgentResponse;
}
