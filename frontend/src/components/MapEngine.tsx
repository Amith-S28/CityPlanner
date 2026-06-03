import React, { useMemo } from 'react';
import DeckGL from '@deck.gl/react';
import { PolygonLayer } from '@deck.gl/layers';
import { Table } from 'apache-arrow';

// Default view state focused on the procedural grid center (0,0)
const INITIAL_VIEW_STATE = {
  longitude: -74.006,
  latitude: 40.7128,
  zoom: 13.5,
  maxZoom: 20,
  pitch: 0,
  maxPitch: 85,
  minPitch: 0,
  bearing: 0,
};





// Helper to generate a closed regular polygon for PolygonLayer (workaround for ColumnLayer bug)
function getRegularPolygon(lon: number, lat: number, radiusMeters: number, sides: number, angleOffsetDegrees: number = 0) {
  const points: [number, number, number][] = [];
  const latOffset = radiusMeters / 111320;
  const lonOffset = radiusMeters / (111320 * Math.cos(lat * Math.PI / 180));
  
  for (let i = 0; i <= sides; i++) {
    const angle = (i * 2 * Math.PI / sides) + (angleOffsetDegrees * Math.PI / 180);
    points.push([
      lon + lonOffset * Math.cos(angle),
      lat + latOffset * Math.sin(angle),
      0.15 // Base elevation offset to prevent Z-fighting
    ]);
  }
  return points;
}

interface MapEngineProps {
  data: Table | null;
  zoneMultipliers?: Record<string, number>;
}

export const MapEngine: React.FC<MapEngineProps> = ({ data, zoneMultipliers }) => {
  // Convert the Arrow Table directly into a format Deck.gl understands.
  // Deck.gl can natively read binary arrays, but mapping them correctly requires
  // telling it how to extract properties from the Arrow format.
  // For maximum performance with Arrow JS, we can extract the typed arrays.
  // Extract these outside useMemo so the DeckGL tooltip can access them without crashing!
  const lons = data?.getChild('x');
  const lats = data?.getChild('y');
  const scores = data?.getChild('score');
  const zones = data?.getChild('zoning_class');
  const fars = data?.getChild('max_floor_area_ratio');
  const parcelIds = data?.getChild('parcel_id');

  const layers = useMemo(() => {
    if (!data || data.numRows === 0) return [];
    if (!lons || !lats || !scores) return [];

    const dataCount = data.numRows;
    const zoneGroups: Record<string, number[]> = {};

    let minLon = Infinity, maxLon = -Infinity;
    let minLat = Infinity, maxLat = -Infinity;

    for (let i = 0; i < dataCount; i++) {
      const zone = zones ? (zones.get(i) as string) : 'default';
      if (!zoneGroups[zone]) zoneGroups[zone] = [];
      zoneGroups[zone].push(i);
      
      const lon = lons.get(i) as number;
      const lat = lats.get(i) as number;
      if (lon < minLon) minLon = lon;
      if (lon > maxLon) maxLon = lon;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
    }

    // Add padding to the bounds (approx 100 meters)
    const padding = 0.001;
    const planePolygon = [
      [minLon - padding, minLat - padding],
      [maxLon + padding, minLat - padding],
      [maxLon + padding, maxLat + padding],
      [minLon - padding, maxLat + padding]
    ];

    const planeLayer = new PolygonLayer({
      id: 'ground-plane',
      data: [{ polygon: planePolygon }],
      getPolygon: (d: { polygon: number[][] }) => d.polygon,
      // Make the ground plane invisible to avoid a large central "park" effect
      getFillColor: [0, 0, 0, 0], // Fully transparent
      filled: false,
      wireframe: false,
      stroked: false,
      pickable: false
    });

    const columnLayers = Object.entries(zoneGroups).map(([zone, indices]) => {
  // Apply multiplier to increase feature count for specific zones
  const multiplier = (zoneMultipliers && zoneMultipliers[zone]) ?? 1;
  const expandedIndices = multiplier > 1 ? Array.from({ length: multiplier }, () => indices).flat() : indices;

      let diskResolution = 4;
      let radius = 22; // Regular buildings have gaps
      const isRoad = zone.startsWith('road_');

      if (isRoad) {
        radius = 36.5; // Slightly larger to ensure overlap and close gaps
        diskResolution = 4;
      }
      else if (zone === 'mall') {
        radius = 45; // larger radius for malls
        diskResolution = 6;
      }
      else if (zone === 'commercial' || zone === 'transit_oriented') diskResolution = 6;
      else if (zone === 'industrial') diskResolution = 8;
      else if (zone === 'green_space' || zone === 'water_park' || zone === 'zoo') {
        radius = 55; // bigger parks and water parks
        diskResolution = 32;
      }
      else if (zone === 'roundabout') { diskResolution = 32; radius = 25; } // Large flat circle
      else if (zone === 'institutional' || zone === 'school') diskResolution = 5;
      else if (zone === 'triangular_parcel') diskResolution = 3;

      return new PolygonLayer({
        // Use expandedIndices for rendering duplicated features
        data: expandedIndices,
        id: `optimization-polygons-${zone}`,

        extruded: true,
        filled: true,
        wireframe: false,
        stroked: false,
        pickable: true,
        elevationScale: 40,
        
        updateTriggers: {
          getPolygon: [data],
          getElevation: [scores],
          getFillColor: [scores]
        },

        getPolygon: (index: number) => {
          const pid = parcelIds ? (parcelIds.get(index) as string) : '';
          if (!pid) return [];
          
          if (pid.endsWith('-merged')) {
            // Skip rendering merged cells for most zones, but render for malls to show more malls
            if (zone !== 'mall') {
              return []; // Skip rendering merged cells completely
            }
          }
          
          const match = pid.match(/-w(\d+)-h(\d+)$/);
          const lon = lons.get(index) as number;
          const lat = lats.get(index) as number;
          
          if (match) {
            const w = parseInt(match[1], 10);
            const h = parseInt(match[2], 10);
            
            // Draw a rectangular box of size w x h cells
            const res_m = 50.0; // resolution in meters
            const gap = 3.0; // gap in meters
            const half_w_m = (w * res_m) / 2 - gap;
            const half_h_m = (h * res_m) / 2 - gap;
            
            let latOffset = half_h_m / 111320;
            let lonOffset = half_w_m / (111320 * Math.cos(lat * Math.PI / 180));
            
            // Increase overall radius for parks (green_space, water_park, zoo) by scaling offsets
            if (zone === 'green_space' || zone === 'water_park' || zone === 'zoo') {
              const parkScale = 1.4; // 40% larger
              latOffset *= parkScale;
              lonOffset *= parkScale;
            }
            
            return [
              [lon - lonOffset, lat - latOffset, 0.15],
              [lon + lonOffset, lat - latOffset, 0.15],
              [lon + lonOffset, lat + latOffset, 0.15],
              [lon - lonOffset, lat + latOffset, 0.15],
              [lon - lonOffset, lat - latOffset, 0.15]
            ];
          }
          
          return getRegularPolygon(lon, lat, radius, diskResolution, 45);
        },
        getElevation: (index: number) => {
          const far = fars ? (fars.get(index) as number) : 1.0;
          const score = scores.get(index) as number;
          
          // Flat features (roads, roundabouts, parks, parking, zoos, water parks) stay flat
          if (
            zone.startsWith('road_') ||
            zone === 'roundabout' ||
            zone === 'green_space' ||
            zone === 'water_park' ||
            zone === 'parking' ||
            zone === 'zoo'
          ) {
            return 0.05;
          }
          
          // Buildings physically shrink into the ground if they don't fit the optimization plan
          return Math.max(0.1, (far * 0.2) + (far * 0.8 * Math.pow(score, 3)));
        },
        getFillColor: (index: number) => {
          const score = scores.get(index) as number;
          
          let baseR = 150, baseG = 150, baseB = 150;
          
          switch(zone) {
            case 'residential':
               baseR = 77; baseG = 187; baseB = 99;
               break;
            case 'commercial':
            case 'transit_oriented':
               baseR = 65; baseG = 161; baseB = 241;
               break;
            case 'industrial':
               baseR = 252; baseG = 228; baseB = 69;
               break;
            case 'mixed_use':
               baseR = 246; baseG = 165; baseB = 184;
               break;
            case 'institutional':
               baseR = 165; baseG = 95; baseB = 172;
               break;
            case 'green_space':
               baseR = 30; baseG = 200; baseB = 50;
               break;
            case 'zoo':
               baseR = 111; baseG = 247; baseB = 181;
               break;
            case 'water_park':
               baseR = 0; baseG = 255; baseB = 255;
               break;
            case 'mall':
               baseR = 255; baseG = 20; baseB = 147;
               break;
            case 'parking':
               baseR = 60; baseG = 60; baseB = 65;
               break;
            case 'road_highway':
               baseR = 15; baseG = 15; baseB = 17;
               break;
            case 'road_arterial':
               baseR = 40; baseG = 40; baseB = 45;
               break;
            case 'road_connector':
               baseR = 80; baseG = 80; baseB = 85;
               break;
            case 'road_normal':
            case 'road_veinal':
               baseR = 70; baseG = 70; baseB = 75; // Darker grey to contrast with the light plane
               break;
            case 'roundabout':
               baseR = 40; baseG = 40; baseB = 45;
               break;
            case 'school':
               baseR = 220; baseG = 120; baseB = 50; // Brick Orange
               break;
            case 'triangular_parcel':
               baseR = 168; baseG = 138; baseB = 100; // Sandy
               break;
          }
          
          // Roads keep their solid dark colors
          if (zone.startsWith('road_') || zone === 'roundabout') {
            return [baseR, baseG, baseB, 255];
          }
          
          // Inefficient buildings fade to dark concrete gray, optimal buildings stay bright
          const gray = 40;
          const factor = Math.max(0, Math.min(1, (score - 0.2) / 0.5)); // score < 0.2 is full gray, score > 0.7 is full color
          
          const r = Math.floor(gray + (baseR - gray) * factor);
          const g = Math.floor(gray + (baseG - gray) * factor);
          const b = Math.floor(gray + (baseB - gray) * factor);
          
          return [r, g, b, 255]; // Solid bright colors, no opacity muting
        }
      });
    });

    return [planeLayer, ...columnLayers];
  }, [data, lons, lats, scores, zones, fars, parcelIds, zoneMultipliers]);

  return (
    <div style={{ position: 'absolute', top: 0, left: 0, width: '100vw', height: '100vh', zIndex: 0, background: 'var(--bg-color)' }}>
      <DeckGL
        initialViewState={INITIAL_VIEW_STATE}
        controller={{ dragRotate: true, touchRotate: true }}
        layers={layers}
        getTooltip={({ index, object }) => {
          const actualIndex = object !== undefined ? (object as number) : index;
          if (actualIndex !== undefined && actualIndex !== -1 && data) {
            const score = data.getChild('score')?.get(actualIndex) as number;
            const pid = data.getChild('parcel_id')?.get(actualIndex) as string;
            const zone = zones ? zones.get(actualIndex) as string : 'Unknown';
            const far = fars ? fars.get(actualIndex) as number : 0;
            return `Parcel: ${pid}\nZone: ${zone} (FAR: ${far.toFixed(1)})\nEfficiency: ${(score * 100).toFixed(1)}%`;
          }
          return null;
        }}
      />
    </div>
  );
};
