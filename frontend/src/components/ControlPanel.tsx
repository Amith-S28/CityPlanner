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
  const chatEndRef = useRef<HTMLDivElement>(null);
  const chatContainerRef = useRef<HTMLDivElement>(null);

  const [gridWidth, setGridWidth] = useState<number>(9);
  const [gridHeight, setGridHeight] = useState<number>(4);
  const [targetPop, setTargetPop] = useState<number>(100000);
  const [targetDensity, setTargetDensity] = useState<number>(0.5);
  
  const [agentPrompt, setAgentPrompt] = useState<string>('');
  const [isThinking, setIsThinking] = useState<boolean>(false);

  // Local state to display smooth animated weights in sliders & numbers
  const [displayWeights, setDisplayWeights] = useState<OptimizationWeights>(weights);
  const isManualChangeRef = useRef<boolean>(false);

  // Initial Entrance Animation using Anime.js
  useEffect(() => {
    const timeline = anime.timeline({ easing: 'easeOutExpo' });

    timeline
      .add({
        targets: panelRef.current,
        translateX: [-420, 0],
        opacity: [0, 1],
        duration: 1400,
        delay: 300
      })
      .add({
        targets: titleRef.current,
        opacity: [0, 1],
        translateY: [20, 0],
        duration: 800,
      }, '-=1000');
  }, []);

  // Sync / Animate displayWeights when weights prop changes from parent
  useEffect(() => {
    if (isManualChangeRef.current) {
      isManualChangeRef.current = false;
      return;
    }

    const currentTargets = { ...displayWeights };
    anime({
      targets: currentTargets,
      ...weights,
      duration: 1200,
      easing: 'easeOutCubic',
      update: () => {
        setDisplayWeights({ ...currentTargets });
      }
    });
  }, [weights]);

  // Chat scroll & animation trigger
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });

    const bubbles = chatContainerRef.current?.querySelectorAll('.chat-bubble-new');
    if (bubbles && bubbles.length > 0) {
      const lastBubble = bubbles[bubbles.length - 1];
      anime({
        targets: lastBubble,
        translateY: [20, 0],
        opacity: [0, 1],
        scale: [0.95, 1],
        duration: 500,
        easing: 'easeOutBack'
      });
      lastBubble.classList.remove('chat-bubble-new');
    }
  }, [promptHistory]);

  const handleSliderChange = (key: keyof OptimizationWeights, value: number) => {
    isManualChangeRef.current = true;
    setDisplayWeights(prev => ({ ...prev, [key]: value }));
    setWeights(prev => ({ ...prev, [key]: value }));
  };

  const handleApply = () => {
    // Pulse animation on the button when clicked
    anime({
      targets: '.btn-apply',
      scale: [1, 0.96, 1],
      duration: 350,
      easing: 'easeInOutQuad'
    });
    onWeightsChange(weights);
  };

  const handleAskGemma = async () => {
    if (!agentPrompt.trim()) return;
    setIsThinking(true);
    
    // Add user message immediately for responsiveness
    const userMsg: ChatMessage = { role: 'user', content: agentPrompt };
    const updatedHistoryWithUser = [...promptHistory, userMsg];
    setPromptHistory(updatedHistoryWithUser);
    setAgentPrompt('');

    try {
      const response = await promptAgent(agentPrompt, promptHistory);
      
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
      
      const newHistory = [...updatedHistoryWithUser, assistantMsg];
      setPromptHistory(newHistory);
      
      setTargetPop(response.target_population);
      setTargetDensity(response.target_density);
      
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

  const parseAndRenderContent = (content: string, role: 'user' | 'assistant') => {
    if (role === 'user') return content;
    try {
      const data = JSON.parse(content);
      return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <div style={{ fontWeight: 600, color: '#10b981', display: 'flex', alignItems: 'center', gap: '4px', fontSize: '0.85rem' }}>
            <span>⚡ Plan Configured</span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px', fontSize: '0.75rem', opacity: 0.9 }}>
            <span>🚶 Walk: {(data.w_walkability * 100).toFixed(0)}%</span>
            <span>🚌 Transit: {(data.w_transit * 100).toFixed(0)}%</span>
            <span>🌳 Green: {(data.w_green_coverage * 100).toFixed(0)}%</span>
            <span>⚡ Grid: {(data.w_electricity_availability * 100).toFixed(0)}%</span>
          </div>
          <div style={{ fontSize: '0.75rem', borderTop: '1px solid rgba(255,255,255,0.1)', paddingTop: '5px', marginTop: '2px', display: 'flex', justifyContent: 'space-between', opacity: 0.8 }}>
            <span>👥 Pop: {data.target_population.toLocaleString()}</span>
            <span>🏢 Dens: {data.target_density}</span>
          </div>
        </div>
      );
    } catch {
      return content;
    }
  };

  const uiSliders: { key: keyof OptimizationWeights, label: string, min: number, max: number, step: number }[] = [
    { key: 'w_walkability', label: '🚶 Walkability', min: 0, max: 1.0, step: 0.01 },
    { key: 'w_transit', label: '🚌 Transit Access', min: 0, max: 1.0, step: 0.01 },
    { key: 'w_green_coverage', label: '🌳 Green Coverage', min: 0, max: 1.0, step: 0.01 },
    { key: 'w_electricity_availability', label: '⚡ Grid Availability', min: 0, max: 1.0, step: 0.01 },
  ];

  return (
    <div 
      ref={panelRef}
      className="glass-panel"
      style={{
        position: 'absolute',
        top: '20px',
        left: '20px',
        width: '370px',
        maxHeight: 'calc(100vh - 40px)',
        padding: '24px',
        overflowY: 'auto',
        zIndex: 10,
        display: 'flex',
        flexDirection: 'column',
        gap: '20px',
        background: 'rgba(20, 24, 33, 0.85)',
        backdropFilter: 'blur(16px)',
        border: '1px solid rgba(255, 255, 255, 0.08)',
        boxShadow: '0 20px 50px rgba(0, 0, 0, 0.3)',
        color: '#e2e8f0',
        borderRadius: '20px',
        opacity: 0, // Initial state for entrance animation
        transform: 'translateX(-420px)'
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid rgba(255,255,255,0.06)', paddingBottom: '12px' }}>
        <h2 ref={titleRef} style={{ margin: 0, fontSize: '1.45rem', fontWeight: 700, background: 'linear-gradient(135deg, #00f2fe 0%, #4facfe 100%)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>
          AUOA Console
        </h2>
        <span style={{ fontSize: '0.7rem', padding: '3px 8px', background: 'rgba(0, 242, 254, 0.1)', border: '1px solid rgba(0, 242, 254, 0.2)', borderRadius: '12px', color: '#00f2fe', fontWeight: 600, letterSpacing: '0.5px' }}>
          LIVE COMPUTE
        </span>
      </div>

      {/* Chat / Ask Gemma Log */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <h3 style={{ margin: 0, fontSize: '0.85rem', fontWeight: 600, color: '#94a3b8', letterSpacing: '0.5px', textTransform: 'uppercase' }}>
          AI Planner Terminal
        </h3>
        
        {/* Messages History */}
        <div 
          ref={chatContainerRef}
          style={{ 
            height: '160px', 
            overflowY: 'auto', 
            background: 'rgba(10, 13, 20, 0.6)', 
            border: '1px solid rgba(255, 255, 255, 0.04)', 
            borderRadius: '10px', 
            padding: '12px', 
            display: 'flex', 
            flexDirection: 'column', 
            gap: '10px',
            scrollBehavior: 'smooth'
          }}
        >
          {promptHistory.length === 0 ? (
            <div style={{ margin: 'auto', textAlign: 'center', fontSize: '0.75rem', color: '#64748b', fontStyle: 'italic', maxWidth: '80%' }}>
              No prompts yet. Tell the AI what kind of city you want to generate.
            </div>
          ) : (
            promptHistory.map((msg, idx) => (
              <div 
                key={idx}
                className="chat-bubble-new"
                style={{
                  alignSelf: msg.role === 'user' ? 'flex-end' : 'flex-start',
                  maxWidth: '85%',
                  background: msg.role === 'user' ? 'linear-gradient(135deg, #0284c7 0%, #0369a1 100%)' : 'rgba(30, 41, 59, 0.9)',
                  border: msg.role === 'user' ? 'none' : '1px solid rgba(255, 255, 255, 0.05)',
                  color: '#f8fafc',
                  padding: '10px 14px',
                  borderRadius: msg.role === 'user' ? '14px 14px 2px 14px' : '14px 14px 14px 2px',
                  fontSize: '0.8rem',
                  lineHeight: '1.4',
                  boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
                  opacity: 0, // Initial state for Anime.js bubble entry
                  transform: 'translateY(20px)'
                }}
              >
                {parseAndRenderContent(msg.content, msg.role)}
              </div>
            ))
          )}
          <div ref={chatEndRef} />
        </div>

        {/* Input prompt */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <textarea 
            rows={2}
            value={agentPrompt}
            onChange={e => setAgentPrompt(e.target.value)}
            disabled={isThinking || isRescoring}
            placeholder="E.g., Prioritize green coverage and residential zoning..."
            style={{ 
              width: '100%', 
              background: 'rgba(15, 23, 42, 0.8)', 
              border: '1px solid rgba(255,255,255,0.08)', 
              color: '#f8fafc', 
              padding: '10px', 
              borderRadius: '8px', 
              resize: 'none', 
              fontSize: '0.8rem',
              outline: 'none',
              transition: 'border-color 0.2s'
            }}
            onFocus={e => e.target.style.borderColor = 'rgba(0, 242, 254, 0.4)'}
            onBlur={e => e.target.style.borderColor = 'rgba(255,255,255,0.08)'}
          />
          <div style={{ display: 'flex', gap: '10px' }}>
            <button 
              onClick={handleAskGemma}
              disabled={isThinking || isRescoring || !agentPrompt.trim()}
              className="btn-agent"
              style={{ 
                flex: 2, 
                padding: '10px', 
                background: isThinking ? '#334155' : 'linear-gradient(135deg, #00f2fe 0%, #4facfe 100%)', 
                border: 'none', 
                color: isThinking ? '#94a3b8' : '#0f172a', 
                borderRadius: '8px', 
                cursor: isThinking ? 'not-allowed' : 'pointer', 
                fontSize: '0.8rem', 
                fontWeight: 700, 
                transition: 'all 0.2s',
                boxShadow: isThinking ? 'none' : '0 4px 15px rgba(0, 242, 254, 0.25)'
              }}
            >
              {isThinking ? 'Gemma is thinking...' : 'Generate Plan'}
            </button>
            <button 
              onClick={handleResetCity}
              disabled={isThinking || isRescoring}
              style={{ 
                flex: 1, 
                padding: '10px', 
                background: '#ef4444', 
                border: 'none', 
                color: 'white', 
                borderRadius: '8px', 
                cursor: 'pointer', 
                fontSize: '0.8rem', 
                fontWeight: 700, 
                transition: 'all 0.2s',
                boxShadow: '0 4px 12px rgba(239, 68, 68, 0.2)'
              }}
              onMouseEnter={e => e.currentTarget.style.background = '#dc2626'}
              onMouseLeave={e => e.currentTarget.style.background = '#ef4444'}
            >
              Reset
            </button>
          </div>
        </div>
      </div>

      {/* Grid Parameters */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', padding: '16px', background: 'rgba(15, 23, 42, 0.4)', borderRadius: '12px', border: '1px solid rgba(255,255,255,0.03)' }}>
        <h3 style={{ margin: 0, fontSize: '0.8rem', fontWeight: 600, color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.5px' }}>City Footprint</h3>
        <div style={{ display: 'flex', gap: '10px' }}>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.7rem', color: '#94a3b8' }}>Width (km)</label>
            <input type="number" min="1" max="50" value={gridWidth} onChange={e => setGridWidth(Number(e.target.value))} style={{ background: 'rgba(10, 13, 20, 0.8)', border: '1px solid rgba(255,255,255,0.06)', color: '#f8fafc', padding: '8px', borderRadius: '6px', fontSize: '0.8rem', outline: 'none' }} />
          </div>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.7rem', color: '#94a3b8' }}>Height (km)</label>
            <input type="number" min="1" max="50" value={gridHeight} onChange={e => setGridHeight(Number(e.target.value))} style={{ background: 'rgba(10, 13, 20, 0.8)', border: '1px solid rgba(255,255,255,0.06)', color: '#f8fafc', padding: '8px', borderRadius: '6px', fontSize: '0.8rem', outline: 'none' }} />
          </div>
        </div>
        <div style={{ display: 'flex', gap: '10px' }}>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.7rem', color: '#94a3b8' }}>Target Pop.</label>
            <input type="number" step="10000" min="10000" max="5000000" value={targetPop} onChange={e => setTargetPop(Number(e.target.value))} style={{ background: 'rgba(10, 13, 20, 0.8)', border: '1px solid rgba(255,255,255,0.06)', color: '#f8fafc', padding: '8px', borderRadius: '6px', fontSize: '0.8rem', outline: 'none' }} />
          </div>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label style={{ fontSize: '0.7rem', color: '#94a3b8' }}>Density</label>
            <input type="number" step="0.1" min="0" max="1" value={targetDensity} onChange={e => setTargetDensity(Number(e.target.value))} style={{ background: 'rgba(10, 13, 20, 0.8)', border: '1px solid rgba(255,255,255,0.06)', color: '#f8fafc', padding: '8px', borderRadius: '6px', fontSize: '0.8rem', outline: 'none' }} />
          </div>
        </div>
        <button 
          onClick={() => onGenerateCity(gridWidth, gridHeight, targetPop, targetDensity)}
          disabled={isRescoring || isThinking}
          style={{ 
            padding: '10px', 
            background: 'rgba(0, 242, 254, 0.08)', 
            border: '1px solid rgba(0, 242, 254, 0.25)', 
            color: '#00f2fe', 
            borderRadius: '6px', 
            cursor: 'pointer', 
            fontSize: '0.8rem', 
            fontWeight: 700,
            transition: 'all 0.2s'
          }}
          onMouseEnter={e => { e.currentTarget.style.background = 'rgba(0, 242, 254, 0.16)' }}
          onMouseLeave={e => { e.currentTarget.style.background = 'rgba(0, 242, 254, 0.08)' }}
        >
          Regenerate City Layout
        </button>
      </div>

      {/* Sliders for Weights */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '15px' }}>
        <h3 style={{ margin: 0, fontSize: '0.85rem', fontWeight: 600, color: '#94a3b8', letterSpacing: '0.5px', textTransform: 'uppercase' }}>
          Objective Weights
        </h3>
        {uiSliders.map(slider => (
          <div key={slider.key} style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', fontWeight: 500 }}>
              <span>{slider.label}</span>
              <span style={{ color: '#00f2fe', fontFamily: 'monospace', fontSize: '0.85rem' }}>
                {(displayWeights[slider.key] * 100).toFixed(0)}%
              </span>
            </div>
            <input 
              type="range"
              min={slider.min}
              max={slider.max}
              step={slider.step}
              value={displayWeights[slider.key]}
              onChange={(e) => handleSliderChange(slider.key, parseFloat(e.target.value))}
              style={{
                width: '100%',
                accentColor: '#00f2fe',
                background: 'rgba(255,255,255,0.1)',
                height: '5px',
                borderRadius: '3px',
                outline: 'none'
              }}
            />
          </div>
        ))}
      </div>

      {/* Feature Multipliers */}
      <div style={{ padding: '16px', background: 'rgba(15, 23, 42, 0.4)', borderRadius: '12px', border: '1px solid rgba(255,255,255,0.03)' }}>
        <h3 style={{ margin: 0, fontSize: '0.8rem', fontWeight: 600, color: '#94a3b8', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Feature Multipliers</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', marginTop: '12px' }}>
          {['mall', 'green_space', 'water_park', 'school'].map(zone => (
            <div key={zone} style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <label style={{ fontSize: '0.7rem', color: '#94a3b8' }}>{zone.replace('_', ' ').toUpperCase()}</label>
              <input
                type="number"
                min={1}
                max={50}
                value={zoneMultipliers[zone] ?? 1}
                onChange={e => setZoneMultipliers(prev => ({ ...prev, [zone]: Math.max(1, Number(e.target.value)) }))}
                style={{ 
                  background: 'rgba(10, 13, 20, 0.8)', 
                  border: '1px solid rgba(255,255,255,0.06)', 
                  color: '#f8fafc', 
                  padding: '6px', 
                  borderRadius: '6px', 
                  fontSize: '0.8rem',
                  outline: 'none',
                  textAlign: 'center'
                }}
              />
            </div>
          ))}
        </div>
      </div>

      <button 
        className="btn-apply"
        onClick={handleApply}
        disabled={isRescoring || isThinking}
        style={{
          marginTop: '5px',
          padding: '12px',
          background: isRescoring ? 'rgba(0, 242, 254, 0.3)' : 'linear-gradient(135deg, #10b981 0%, #059669 100%)',
          border: 'none',
          borderRadius: '10px',
          color: '#0f172a',
          fontSize: '0.9rem',
          fontWeight: 700,
          cursor: isRescoring ? 'not-allowed' : 'pointer',
          transition: 'all 0.3s ease',
          boxShadow: isRescoring ? 'none' : '0 4px 15px rgba(16, 185, 129, 0.25)'
        }}
      >
        {isRescoring ? 'RESCORING ENGINE...' : 'OPTIMIZE CITY SCORING'}
      </button>
    </div>
  );
};
