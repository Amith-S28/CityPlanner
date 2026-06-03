import { useEffect, useRef, useState } from 'react';
import anime from 'animejs/lib/anime.es.js';
import type { OptimizationWeights, ChatMessage } from '../services/api';
import { promptAgent } from '../services/api';

interface ControlPanelProps {
  weights: OptimizationWeights;
  setWeights: React.Dispatch<React.SetStateAction<OptimizationWeights>>;
  onWeightsChange: (weights: OptimizationWeights) => void;
  onGenerateCity: (
    width: number, 
    height: number, 
    pop: number, 
    dens: number, 
    customWeights?: OptimizationWeights,
    prompt?: string
  ) => void;
  isRescoring: boolean;
  promptHistory: ChatMessage[];
  setPromptHistory: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  zoneMultipliers: Record<string, number>;
  setZoneMultipliers: React.Dispatch<React.SetStateAction<Record<string, number>>>;
}

export const ControlPanel: React.FC<ControlPanelProps> = ({ 
  weights, 
  setWeights, 
  onWeightsChange, 
  onGenerateCity, 
  isRescoring,
  promptHistory,
  setPromptHistory,
  zoneMultipliers,
  setZoneMultipliers
}) => {
  const panelRef = useRef<HTMLDivElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  
  const [gridWidth, setGridWidth] = useState<number>(9);
  const [gridHeight, setGridHeight] = useState<number>(4);
  const [targetPop, setTargetPop] = useState<number>(100000);
  const [targetDensity, setTargetDensity] = useState<number>(0.5);
  
  const [agentPrompt, setAgentPrompt] = useState<string>('');
  const [isThinking, setIsThinking] = useState<boolean>(false);
  
  // Keep input fields in sync when parent weights state changes (e.g. from Gemma response)
  useEffect(() => {
    // Optional: Synchronize other local states if needed
  }, [weights]);

  // Initial Entrance Animation using Anime.js
  useEffect(() => {
    const timeline = anime.timeline({ easing: 'easeOutExpo' });

    timeline
      .add({
        targets: panelRef.current,
        translateX: [-400, 0],
        opacity: [0, 1],
        duration: 1200,
        delay: 500
      })
      .add({
        targets: titleRef.current,
        opacity: [0, 1],
        translateY: [20, 0],
        duration: 800,
      }, '-=800');
  }, []);

  const handleSliderChange = (key: keyof OptimizationWeights, value: number) => {
    setWeights(prev => ({ ...prev, [key]: value }));
  };

  const handleApply = () => {
    // Pulse animation on the button when clicked
    anime({
      targets: '.btn-apply',
      scale: [1, 0.95, 1],
      duration: 300,
      easing: 'easeInOutQuad'
    });
    onWeightsChange(weights);
  };

  const handleAskGemma = async () => {
    if (!agentPrompt.trim()) return;
    setIsThinking(true);
    try {
      const response = await promptAgent(agentPrompt, promptHistory);
      
      const userMsg: ChatMessage = { role: 'user', content: agentPrompt };
      const assistantMsg: ChatMessage = { 
        role: 'assistant', 
        content: JSON.stringify({
          w_air_quality: response.weights.w_air_quality,
          w_solar_irradiance: response.weights.w_solar_irradiance,
          w_wind_comfort: response.weights.w_wind_comfort,
          w_sewage_capacity: response.weights.w_sewage_capacity,
          w_water_pressure: response.weights.w_water_pressure,
          w_electricity_availability: response.weights.w_electricity_availability,
          w_telecom_coverage: response.weights.w_telecom_coverage,
          w_hospital_access: response.weights.w_hospital_access,
          w_fire_station_access: response.weights.w_fire_station_access,
          w_noise_comfort: response.weights.w_noise_comfort,
          w_walkability: response.weights.w_walkability,
          w_transit: response.weights.w_transit,
          w_road_density: response.weights.w_road_density,
          w_green_coverage: response.weights.w_green_coverage,
          w_floor_area_ratio: response.weights.w_floor_area_ratio,
          target_population: response.target_population,
          target_density: response.target_density
        })
      };
      
      const newHistory = [...promptHistory, userMsg, assistantMsg];
      setPromptHistory(newHistory);
      
      setTargetPop(response.target_population);
      setTargetDensity(response.target_density);
      
      // Combine all user prompts
      const userPrompts = newHistory
        .filter(msg => msg.role === 'user')
        .map(msg => msg.content)
        .join(' ');
      
      onGenerateCity(
        gridWidth, 
        gridHeight, 
        response.target_population, 
        response.target_density, 
        response.weights, 
        userPrompts
      );
      
      setAgentPrompt('');
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : String(err);
      alert(`Agent failed: ${message}`);
    } finally {
      setIsThinking(false);
    }
  };

  const handleResetCity = () => {
    const defaultWeights: OptimizationWeights = {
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
    setPromptHistory([]);
    setWeights(defaultWeights);
    setTargetPop(100000);
    setTargetDensity(0.5);
    onGenerateCity(gridWidth, gridHeight, 100000, 0.5, defaultWeights, '');
  };

  // Define the sliders we want to expose for the demo
  const uiSliders: { key: keyof OptimizationWeights, label: string, min: number, max: number, step: number }[] = [
    { key: 'w_walkability', label: 'Walkability', min: 0, max: 1.0, step: 0.01 },
    { key: 'w_transit', label: 'Transit Access', min: 0, max: 1.0, step: 0.01 },
    { key: 'w_green_coverage', label: 'Green Coverage', min: 0, max: 1.0, step: 0.01 },
    { key: 'w_electricity_availability', label: 'Grid Availability', min: 0, max: 1.0, step: 0.01 },
  ];

  return (
    <div 
      ref={panelRef}
      className="glass-panel anime-hidden"
      style={{
        position: 'absolute',
        top: '20px',
        left: '20px',
        width: '340px',
        maxHeight: 'calc(100vh - 40px)',
        padding: '24px',
        overflowY: 'auto',
        zIndex: 10, // Above Deck.gl
        display: 'flex',
        flexDirection: 'column',
        gap: '20px'
      }}
    >
      <h2 ref={titleRef} style={{ margin: 0, fontSize: '1.4rem', fontWeight: 600, color: 'var(--accent-cyan)' }}>
        AUOA Console
      </h2>
      
      <p style={{ margin: 0, fontSize: '0.85rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
        Generate procedural cities and adjust objective weights dynamically.
      </p>
 
      <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', padding: '12px', background: '#f5f5f5', borderRadius: '8px', border: 'none' }}>
        <h3 style={{ margin: 0, fontSize: '0.9rem', color: 'var(--accent-cyan)' }}>Ask Gemma (AI Planner)</h3>
        <textarea 
          rows={3}
          value={agentPrompt}
          onChange={e => setAgentPrompt(e.target.value)}
          placeholder="E.g. Design a dense commercial hub with high transit access but prioritize green spaces."
          style={{ width: '100%', background: '#f5f5f5', border: 'none', color: 'black', padding: '8px', borderRadius: '4px', resize: 'none', fontSize: '0.8rem' }}
        />
        <div style={{ display: 'flex', gap: '10px' }}>
          <button 
            onClick={handleAskGemma}
            disabled={isThinking || isRescoring || !agentPrompt.trim()}
            style={{ flex: 1, padding: '8px', background: isThinking ? '#e0e0e0' : 'var(--accent-cyan)', border: 'none', color: isThinking ? 'white' : 'black', borderRadius: '4px', cursor: 'pointer', fontSize: '0.8rem', fontWeight: 600, transition: 'all 0.2s' }}
          >
            {isThinking ? 'Gemma is thinking...' : 'Generate Plan'}
          </button>
          <button 
            onClick={handleResetCity}
            disabled={isThinking || isRescoring}
            style={{ flex: 1, padding: '8px', background: '#dc2626', border: 'none', color: 'white', borderRadius: '4px', cursor: 'pointer', fontSize: '0.8rem', fontWeight: 600, transition: 'all 0.2s' }}
          >
            New City
          </button>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', padding: '12px', background: '#f5f5f5', borderRadius: '8px', border: 'none' }}>
        <h3 style={{ margin: 0, fontSize: '0.9rem', color: 'var(--text-primary)' }}>City Generation</h3>
        <div style={{ display: 'flex', gap: '10px' }}>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Width (km)</label>
            <input type="number" min="1" max="50" value={gridWidth} onChange={e => setGridWidth(Number(e.target.value))} style={{ background: '#f5f5f5', border: 'none', color: 'black', padding: '6px', borderRadius: '4px' }} />
          </div>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Height (km)</label>
            <input type="number" min="1" max="50" value={gridHeight} onChange={e => setGridHeight(Number(e.target.value))} style={{ background: '#f5f5f5', border: 'none', color: 'black', padding: '6px', borderRadius: '4px' }} />
          </div>
        </div>
        <div style={{ display: 'flex', gap: '10px' }}>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Target Pop.</label>
            <input type="number" step="10000" min="10000" max="5000000" value={targetPop} onChange={e => setTargetPop(Number(e.target.value))} style={{ background: '#f5f5f5', border: 'none', color: 'black', padding: '6px', borderRadius: '4px' }} />
          </div>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Density (0-1)</label>
            <input type="number" step="0.1" min="0" max="1" value={targetDensity} onChange={e => setTargetDensity(Number(e.target.value))} style={{ background: '#f5f5f5', border: 'none', color: 'black', padding: '6px', borderRadius: '4px' }} />
          </div>
        </div>
        <button 
          onClick={() => onGenerateCity(gridWidth, gridHeight, targetPop, targetDensity)}
          disabled={isRescoring}
          style={{ padding: '8px', background: '#d0f8fa', border: 'none', color: 'black', borderRadius: '4px', cursor: 'pointer', fontSize: '0.8rem', fontWeight: 600 }}
        >
          Generate City
        </button>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', marginTop: '10px' }}>
        {uiSliders.map(slider => (
          <div key={slider.key} style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.85rem' }}>
              <span>{slider.label}</span>
              <span style={{ color: 'var(--accent-emerald)' }}>{weights[slider.key].toFixed(1)}</span>
            </div>
            <input 
              type="range"
              min={slider.min}
              max={slider.max}
              step={slider.step}
              value={weights[slider.key]}
              onChange={(e) => handleSliderChange(slider.key, parseFloat(e.target.value))}
              className="auoa-slider"
              style={{
                width: '100%',
                accentColor: 'var(--accent-cyan)'
              }}
            />
          </div>
        ))}
      </div>

      {/* Feature Multipliers Section */}
      <div style={{ marginTop: '12px', padding: '12px', background: '#f5f5f5', borderRadius: '8px' }}>
        <h3 style={{ margin: 0, fontSize: '0.9rem', color: 'var(--accent-cyan)' }}>Feature Multipliers</h3>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '8px' }}>
          {['mall', 'green_space', 'water_park', 'school'].map(zone => (
            <div key={zone} style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <label style={{ minWidth: '80px', fontSize: '0.85rem' }}>{zone.replace('_', ' ').toUpperCase()}</label>
              <input
                type="number"
                min={1}
                value={zoneMultipliers[zone] ?? 1}
                onChange={e => setZoneMultipliers(prev => ({ ...prev, [zone]: Math.max(1, Number(e.target.value)) }))}
                style={{ width: '60px', padding: '4px', borderRadius: '4px', border: '1px solid #ccc' }}
              />
            </div>
          ))}
        </div>
      </div>

      <button 
        className="btn-apply"
        onClick={handleApply}
        disabled={isRescoring}
        style={{
          marginTop: '10px',
          padding: '12px',
          background: isRescoring ? '#c0f4f7' : '#e0fafa',
          border: 'none',
          borderRadius: '8px',
          color: 'var(--text-primary)',
          fontSize: '0.9rem',
          fontWeight: 600,
          cursor: isRescoring ? 'not-allowed' : 'pointer',
          transition: 'all 0.2s ease'
        }}
        onMouseEnter={(e) => {
          if (!isRescoring) e.currentTarget.style.background = '#c0f4f7';
        }}
        onMouseLeave={(e) => {
          if (!isRescoring) e.currentTarget.style.background = '#e0fafa';
        }}
      >
        {isRescoring ? 'Rescoring...' : 'OPTIMIZE'}
      </button>
    </div>
  );
};
