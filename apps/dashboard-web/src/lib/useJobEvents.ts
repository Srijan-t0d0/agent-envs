import { useEffect, useState } from "react";

/**
 * Calls `onJobChange` for every status event while `isEnabled`, and returns
 * whether the stream is connected. The browser reconnects by itself and sends
 * the last event id, so no change is missed.
 */
export function useJobEvents(
  jobId: string,
  isEnabled: boolean,
  onJobChange: () => void,
): boolean {
  const [isConnected, setIsConnected] = useState(false);
  useEffect(() => {
    if (!isEnabled) return;
    const eventSource = new EventSource(
      `/api/jobs/${encodeURIComponent(jobId)}/events`,
    );
    eventSource.onopen = () => setIsConnected(true);
    eventSource.onerror = () => setIsConnected(false);
    eventSource.onmessage = onJobChange;
    return () => {
      eventSource.close();
      setIsConnected(false);
    };
  }, [jobId, isEnabled, onJobChange]);
  return isConnected;
}
