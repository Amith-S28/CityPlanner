import React from 'react';
import { Table } from 'apache-arrow';

interface LegendProps {
  data: Table | null;
}

export const Legend: React.FC<LegendProps> = ({ data }) => {
  const counts = React.useMemo(() => {
    const counts = {
      residential_low: 0,
      residential_high: 0,
      commercial: 0,
      industrial: 0,
      mixed_use: 0,
      institutional: 0,
      green_space: 0,
      zoo: 0,
      water_park: 0,
      school: 0,
      triangular_parcel: 0,
      mall: 0,
      parking: 0,
      highway: 0,
      arterial: 0,
      connector: 0,
      veinal: 0,
      roundabout: 0,
    };

    if (!data) return counts;

    const parcelIds = data.getChild('parcel_id');
    const zones = data.getChild('zoning_class');
    const fars = data.getChild('max_floor_area_ratio');

    if (!parcelIds || !zones) return counts;

    const len = data.numRows;
    for (let i = 0; i < len; i++) {
      const pid = parcelIds.get(i) as string;
      if (!pid || pid.endsWith('-merged')) {
        continue; // Only count distinct, non-merged structures
      }

      const zone = zones.get(i) as string;
      const far = fars ? (fars.get(i) as number) : 1.0;

      if (zone === 'residential') {
        if (far < 3.0) {
          counts.residential_low++;
        } else {
          counts.residential_high++;
        }
      } else if (zone === 'commercial' || zone === 'transit_oriented') {
        counts.commercial++;
      } else if (zone === 'industrial') {
        counts.industrial++;
      } else if (zone === 'mixed_use') {
        counts.mixed_use++;
      } else if (zone === 'institutional') {
        counts.institutional++;
      } else if (zone === 'green_space') {
        counts.green_space++;
      } else if (zone === 'zoo') {
        counts.zoo++;
      } else if (zone === 'water_park') {
        counts.water_park++;
      } else if (zone === 'school') {
        counts.school++;
      } else if (zone === 'triangular_parcel') {
        counts.triangular_parcel++;
      } else if (zone === 'mall') {
        counts.mall++;
      } else if (zone === 'parking') {
        counts.parking++;
      } else if (zone === 'road_highway') {
        counts.highway++;
      } else if (zone === 'road_arterial') {
        counts.arterial++;
      } else if (zone === 'road_connector') {
        counts.connector++;
      } else if (zone === 'road_normal' || zone === 'road_veinal') {
        counts.veinal++;
      } else if (zone === 'roundabout') {
        counts.roundabout++;
      }
    }

    return counts;
  }, [data]);

  return (
    <div style={{
      position: 'absolute',
      bottom: '20px',
      right: '20px',
      background: 'white',
      border: 'none',
      boxShadow: 'none',
      borderRadius: '12px',
      padding: '16px',
      color: 'var(--text-primary)',
      zIndex: 10,
      width: '280px',
      maxHeight: '400px',
      overflowY: 'auto'
    }}>
      <h3 style={{ margin: '0 0 12px 0', fontSize: '16px', borderBottom: 'none', paddingBottom: '8px' }}>
        Zoning & Network Legend
      </h3>
      
      <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <LegendItem color="rgb(77, 187, 99)" label="Low Density House" shape="Square" count={counts.residential_low} />
        <LegendItem color="rgb(77, 187, 99)" label="High Density Res." shape="Square" count={counts.residential_high} />
        <LegendItem color="rgb(65, 161, 241)" label="Commercial / Transit" shape="Hexagon" count={counts.commercial} />
        <LegendItem color="rgb(252, 228, 69)" label="Industrial" shape="Octagon" count={counts.industrial} />
        <LegendItem color="rgb(246, 165, 184)" label="Mixed Use" shape="Square" count={counts.mixed_use} />
        <LegendItem color="rgb(165, 95, 172)" label="Institutional" shape="Pentagon" count={counts.institutional} />
        <LegendItem color="rgb(30, 200, 50)" label="Green Space / Park" shape="Circle" count={counts.green_space} />
        <LegendItem color="rgb(255, 20, 147)" label="Mall" shape="Square" count={counts.mall} />
        <LegendItem color="rgb(111, 247, 181)" label="Zoo" shape="Circle" count={counts.zoo} />
        <LegendItem color="rgb(0, 255, 255)" label="Water Park" shape="Circle" count={counts.water_park} />
        <LegendItem color="rgb(60, 60, 65)" label="Parking" shape="Square" count={counts.parking} />
        <LegendItem color="rgb(220, 120, 50)" label="School" shape="Pentagon" count={counts.school} />
        <LegendItem color="rgb(168, 138, 100)" label="Triangular Parcel" shape="Triangle" count={counts.triangular_parcel} />
        
        <LegendItem color="rgb(15, 15, 17)" label="Highway" shape="Flat Square" count={counts.highway} />
        <LegendItem color="rgb(40, 40, 45)" label="Arterial Road" shape="Flat Square" count={counts.arterial} />
        <LegendItem color="rgb(80, 80, 85)" label="Connector Road" shape="Flat Square" count={counts.connector} />
        <LegendItem color="rgb(120, 120, 125)" label="Veinal / Local Road" shape="Flat Square" count={counts.veinal} />
        <LegendItem color="rgb(40, 40, 45)" label="Roundabout" shape="Flat Circle" count={counts.roundabout} />
      </div>
    </div>
  );
};

const LegendItem: React.FC<{ color: string; label: string; shape: string; count: number }> = ({ color, label, shape, count }) => (
  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
      <div style={{
        width: '14px',
        height: '14px',
        backgroundColor: color,
        borderRadius: shape.includes('Circle') ? '50%' : '2px',
        border: 'none'
      }}></div>
      <span style={{ fontSize: '13px' }}>
        {label} <strong style={{ color: 'var(--text-primary)', marginLeft: '4px' }}>({count})</strong>
      </span>
    </div>
    <span style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>{shape}</span>
  </div>
);
