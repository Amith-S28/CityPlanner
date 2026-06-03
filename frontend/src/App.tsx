import { useEffect, useState } from 'react';
import { MapEngine } from './components/MapEngine';
import { ControlPanel } from './components/ControlPanel';
import { Legend } from './components/Legend';
import { Table } from 'apache-arrow';
import type { OptimizationWeights, ChatMessage } from './services/api';
import { DEFAULT_WEIGHTS, initialOptimize, rescoreOptimization } from './services/api';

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
      {error && (
        <div style={{
          position: 'absolute',
          bottom: '20px',
          right: '20px',
          background: '#dc2626',
          color: 'white',
          padding: '12px 24px',
          borderRadius: '8px',
          zIndex: 100,
          backdropFilter: 'blur(8px)'
        }}>
          {error}
        </div>
      )}
    </>
  );
}

export default App;
