import type { AudioNode, AudioNodesResponse } from "@hackathon418/shared";
import { useEffect, useState } from "react";
import { engine, useConnection } from "@/data";

const POLL_MS = 2000;

export function useAudioNodes(): AudioNode[] {
  const connection = useConnection();
  const [nodes, setNodes] = useState<AudioNode[]>([]);
  const live = connection.kind === "live";
  useEffect(() => {
    if (!live) {
      setNodes([]);
      return;
    }
    let alive = true;
    const poll = () =>
      engine.get<AudioNodesResponse>("/audio/nodes").then(
        (r) => alive && setNodes(r.nodes),
        () => {},
      );
    void poll();
    const timer = setInterval(poll, POLL_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [live]);
  return nodes;
}
