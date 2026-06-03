import React, { useEffect, useRef } from 'react';
import { Table } from 'apache-arrow';
import anime from 'animejs/lib/anime.es.js';

interface LegendProps {
  data: Table | null;
}

export const Legend: React.FC<LegendProps> = ({ data }) => {
  const legendRef = useRef<HTMLDivElement>(null);
  const itemsContainerRef = useRef<HTMLDivElement>(null);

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

  // Entrance animations using Anime.js
  useEffect(() => {
    // 1. Slide in the Legend Panel from right
    anime({
      targets: legendRef.current,
      translateX: [300, 0],
      opacity: [0, 1],
      duration: 1000,
      easing: 'easeOutElastic(1, 0.85)',
      delay: 700
    });

    // 2. Stagger fade-in the items inside
    if (itemsContainerRef.current) {
      const items = itemsContainerRef.current.querySelectorAll('.legend-item-row');
      anime({
        targets: items,
        opacity: [0, 1],
        translateX: [15, 0],
        delay: anime.stagger(40, { start: 1000 }),
        duration: 600,
        easing: 'easeOutQuad'
      });
    }
  }, []);

  return (
    <div 
      ref={legendRef}
      style={{
        position: 'absolute',
        bottom: '20px',
        right: '20px',
        background: 'rgba(255, 255, 255, 0.85)',
        backdropFilter: 'blur(16px)',
        border: '1px solid rgba(255, 255, 255, 0.4)',
        boxShadow: '0 8px 32px 0 rgba(0, 143, 163, 0.12)',
        borderRadius: '16px',
        padding: '20px',
        color: 'var(--text-primary)',
        zIndex: 10,
        width: '300px',
        maxHeight: '440px',
        overflowY: 'auto',
        opacity: 0, // Initial state for Anime.js
        transform: 'translateX(300px)'
      }}
    >
      <h3 style={{ 
        margin: '0 0 16px 0', 
        fontSize: '15px', 
        fontWeight: 600, 
        borderBottom: '1px solid rgba(0, 0, 0, 0.08)', 
        paddingBottom: '10px',
        color: 'var(--accent-cyan)',
        letterSpacing: '0.5px'
      }}>
        Zoning & Network Legend
      </h3>
      
      <div 
        ref={itemsContainerRef}
        style={{ display: 'flex', flexDirection: 'column', gap: '11px' }}
      >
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
        
        <div style={{ height: '1px', background: 'rgba(0, 0, 0, 0.05)', margin: '4px 0' }}></div>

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
  <div 
    className="legend-item-row"
    style={{ 
      display: 'flex', 
      alignItems: 'center', 
      justifyContent: 'space-between',
      opacity: 0, // Initial state for staggering
      transform: 'translateX(15px)'
    }}
  >
    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
      <div style={{
        width: '14px',
        height: '14px',
        backgroundColor: color,
        borderRadius: shape.includes('Circle') ? '50%' : shape.includes('Triangle') ? '0' : '3px',
        border: 'none',
        boxShadow: '0 2px 4px rgba(0,0,0,0.1)',
        // Simple shape visual workaround
        clipPath: shape === 'Triangle' ? 'polygon(50% 0%, 0% 100%, 100% 100%)' : 'none'
      }}></div>
      <span style={{ fontSize: '12.5px', fontWeight: 500 }}>
        {label} <strong style={{ color: 'var(--text-primary)', marginLeft: '4px' }}>({count})</strong>
      </span>
    </div>
    <span style={{ fontSize: '10.5px', color: 'var(--text-secondary)', fontWeight: 500 }}>{shape}</span>
  </div>
);

