import { useEffect, useState, useRef } from 'react';
import { MapEngine } from './components/MapEngine';
import { ControlPanel } from './components/ControlPanel';
import { Legend } from './components/Legend';
import { Table } from 'apache-arrow';
import anime from 'animejs/lib/anime.es.js';
import type { OptimizationWeights, ChatMessage } from './services/api';
import { DEFAULT_WEIGHTS, initialOptimize, rescoreOptimization } from './services/api';

// Stunning geometric loading overlay using Anime.js
function Loader() {
  const circleRef1 = useRef<SVGCircleElement>(null);
  const circleRef2 = useRef<SVGCircleElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Fade in loader container
    anime({
      targets: containerRef.current,
      opacity: [0, 1],
      duration: 350,
      easing: 'easeOutQuad'
    });

    // Animate outer SVG circle
    anime({
      targets: circleRef1.current,
      strokeDashoffset: [250, 0],
      duration: 1600,
      loop: true,
      direction: 'alternate',
      easing: 'easeInOutSine'
    });

    // Animate inner SVG circle
    anime({
      targets: circleRef2.current,
      strokeDashoffset: [180, 0],
      duration: 1200,
      loop: true,
      direction: 'alternate',
      easing: 'easeInOutSine'
    });

    // Continuous rotation of the SVG container
    anime({
      targets: '.loader-svg-rotator',
      rotate: 360,
      duration: 2500,
      loop: true,
      easing: 'linear'
    });
  }, []);

  return (
    <div 
      ref={containerRef}
      style={{
        position: 'absolute',
        top: 0,
        left: 0,
        width: '100vw',
        height: '100vh',
        background: 'rgba(10, 15, 24, 0.65)',
        backdropFilter: 'blur(8px)',
        zIndex: 99,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        color: '#00f2fe',
        gap: '24px',
        opacity: 0
      }}
    >
      <div className="loader-svg-rotator" style={{ width: '80px', height: '80px' }}>
        <svg viewBox="0 0 100 100" width="80" height="80">
          <circle 
            ref={circleRef1}
            cx="50" 
            cy="50" 
            r="40" 
            fill="none" 
            stroke="#00f2fe" 
            strokeWidth="4" 
            strokeDasharray="250"
            strokeLinecap="round"
          />
          <circle 
            ref={circleRef2}
            cx="50" 
            cy="50" 
            r="30" 
            fill="none" 
            stroke="#10b981" 
            strokeWidth="3" 
            strokeDasharray="180"
            strokeLinecap="round"
          />
        </svg>
      </div>
      <div style={{ 
        fontWeight: 700, 
        fontSize: '0.85rem', 
        letterSpacing: '3px', 
        textTransform: 'uppercase', 
        textShadow: '0 0 15px rgba(0, 242, 254, 0.4)',
        background: 'linear-gradient(135deg, #00f2fe 0%, #10b981 100%)',
        WebkitBackgroundClip: 'text',
        WebkitTextFillColor: 'transparent'
      }}>
        RUNNING GIS COMPUTE ENGINE...
      </div>
    </div>
  );
}

function App() {
  const [data, setData] = useState<Table | null>(null);
  const [weights, setWeights] = useState<OptimizationWeights>(DEFAULT_WEIGHTS);
  const [zoneMultipliers, setZoneMultipliers] = useState<Record<string, number>>({ mall: 1, green_space: 1, water_park: 1, school: 1 });
  const [isRescoring, setIsRescoring] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [promptHistory, setPromptHistory] = useState<ChatMessage[]>([]);

  // Initial Load - Call full optimize pipeline
  useEffect(() => {
    const fetchInitialData = async () => {
      try {
        const table = await initialOptimize(DEFAULT_WEIGHTS, 9, 4, 50000, 100000, 0.5, undefined, 50.0);
        setData(table);
      } catch (err: unknown) {
        const message = err instanceof Error ? err.message : 'Failed to fetch data';
        setError(message);
        console.error(err);
      }
    };
    fetchInitialData();
  }, []);

  const handleGenerateCity = async (
    width: number,
    height: number,
    pop: number,
    dens: number,
    customWeights?: OptimizationWeights,
    prompt?: string,
    resolutionM: number = 50.0
  ) => {
    setIsRescoring(true);
    setError(null);
    const activeWeights = customWeights || weights;
    try {
      const table = await initialOptimize(activeWeights, width, height, 50000, pop, dens, prompt, resolutionM);
      setData(table);
      if (customWeights) {
        setWeights(customWeights);
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Generation failed';
      setError(message);
      console.error(err);
    } finally {
      setIsRescoring(false);
    }
  };

  // Handle User Rescore Trigger
  const handleWeightsChange = async (newWeights: OptimizationWeights) => {
    setIsRescoring(true);
    setError(null);
    try {
      const newTable = await rescoreOptimization(newWeights);
      setData(newTable);
      setWeights(newWeights);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : '';
      if (msg.includes("No active optimization session") || msg.includes("400")) {
        console.warn("Session lost, regenerating city...");
        await handleGenerateCity(9, 4, 100000, 0.5, newWeights);
      } else {
        setError(e instanceof Error ? e.message : 'Rescore failed');
      }
    } finally {
      setIsRescoring(false);
    }
  };

  return (
    <>
      <MapEngine data={data} zoneMultipliers={zoneMultipliers} />
      <ControlPanel 
        weights={weights}
        setWeights={setWeights}
        onWeightsChange={handleWeightsChange} 
        onGenerateCity={handleGenerateCity}
        isRescoring={isRescoring} 
        promptHistory={promptHistory}
        setPromptHistory={setPromptHistory}
        zoneMultipliers={zoneMultipliers}
        setZoneMultipliers={setZoneMultipliers}
      />
      <Legend data={data} />
      
      {isRescoring && <Loader />}

      {error && (
        <div style={{
          position: 'absolute',
          bottom: '20px',
          right: '20px',
          background: '#ef4444',
          color: 'white',
          padding: '14px 28px',
          borderRadius: '10px',
          zIndex: 100,
          boxShadow: '0 10px 25px rgba(239, 68, 68, 0.3)',
          fontWeight: 600,
          fontSize: '0.85rem'
        }}>
          {error}
        </div>
      )}
    </>
  );
}

export default App;
