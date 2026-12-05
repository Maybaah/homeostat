import type { ComfortDimension, FeedbackResponse } from "@hackathon418/shared";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ViewFrame } from "@/app/ViewFrame";
import { engine, useBeliefs, useMode, useModules, usePeople, useRooms, useTruth } from "@/data";
import { EmptyState } from "@/primitives";
import { REPLAY_REASON, useEngineAction, useSupports } from "../home/engineAction";
import { ChatCalibration, type ChatResult } from "./ChatCalibration";
import { useComfortDetail } from "./comfortData";
import { ConflictStage, type Ghost, type Stage } from "./ConflictStage";
import { PersonCard } from "./PersonCard";

const SCENARIO_STAGE: Record<"hoodie-day" | "light-conflict", Stage> = {
  "hoodie-day": { room: "living", dimension: "temperature" },
  "light-conflict": { room: "living", dimension: "light" },
};

export function PeopleView() {
  const people = usePeople();
  const rooms = useRooms();
  const beliefs = useBeliefs();
  const truth = useTruth();
  const modules = useModules();
  const mode = useMode();
  const { decisions, refresh } = useComfortDetail();
  const canChat = useSupports("POST", "/feedback");
  const chat = useEngineAction();
  const [picked, setPicked] = useState<Stage | null>(null);
  const [dimension, setDimension] = useState<ComfortDimension>("temperature");
  const [speakerId, setSpeakerId] = useState<string | null>(null);
  const [result, setResult] = useState<ChatResult>(null);
  const [recent, setRecent] = useState(false);

  const busiest = useMemo(() => {
    const counts = new Map<string, number>();
    for (const belief of Object.values(beliefs)) counts.set(belief.room, (counts.get(belief.room) ?? 0) + 1);
    let best: string | null = null;
    for (const room of rooms) {
      const n = counts.get(room.id) ?? 0;
      if (n > 0 && (best === null || n > (counts.get(best) ?? 0))) best = room.id;
    }
    return best ?? rooms.find((r) => r.kind === "living")?.id ?? rooms[0]?.id ?? "";
  }, [beliefs, rooms]);

  const stage: Stage = picked ?? { room: busiest, dimension };
  const decision = decisions.find((d) => d.room === stage.room && d.dimension === stage.dimension);
  const speaker = people.find((p) => p.id === speakerId) ?? people[0];
  const roomName = useCallback((id: string) => (id === "away" ? "Out of the house" : (rooms.find((r) => r.id === id)?.name ?? id)), [rooms]);
  const speakerRoom = speaker ? (beliefs[speaker.id]?.room && beliefs[speaker.id].room !== "unknown" ? beliefs[speaker.id].room : truth[speaker.id]?.room) : undefined;
  const thermalSource = modules.find((m) => m.id === "comfort.thermal")?.source ?? modules.find((m) => m.area === "comfort")?.source ?? null;
  const parserSource = modules.find((m) => m.id === "comfort.parser")?.source ?? null;

  useEffect(() => {
    if (!result) return;
    setRecent(true);
    const timer = setTimeout(() => setRecent(false), 12000);
    return () => clearTimeout(timer);
  }, [result]);

  const ghost: Ghost =
    recent && result && result.response.idealBefore !== undefined && result.response.idealAfter !== undefined
      ? { person: result.response.intent.person, room: result.response.room, dimension: result.response.intent.dimension, idealBefore: result.response.idealBefore, idealAfter: result.response.idealAfter }
      : null;

  const send = (text: string) => {
    if (!speaker) return;
    const before = decisions;
    void chat.run(async () => {
      const response = await engine.post<FeedbackResponse>("/feedback", { person: speaker.id, text, room: speakerRoom && speakerRoom !== "away" ? speakerRoom : undefined });
      const match = (d: { room: string; dimension: string }) => d.room === response.room && d.dimension === response.intent.dimension;
      const occupied = before.find(match)?.perPerson.some((s) => s.person === response.intent.person);
      setResult({
        response,
        text,
        targetBefore: occupied ? before.find(match)?.target : undefined,
        targetAfter: occupied ? response.decisions?.find(match)?.target : undefined,
      });
      setPicked({ room: response.room, dimension: response.intent.dimension });
      refresh();
    });
  };

  const scenario = (id: "hoodie-day" | "light-conflict") => {
    setPicked(SCENARIO_STAGE[id]);
    void engine.control({ action: "scenario", scenario: id }).then(() => {
      setTimeout(refresh, 1200);
    });
  };

  if (people.length === 0 || rooms.length === 0) {
    return (
      <ViewFrame view="people">
        <EmptyState title="Waiting for the housemates" body="Their preferences and the room's compromise appear as soon as the engine or the bundled recording sends its first snapshot." />
      </ViewFrame>
    );
  }

  return (
    <ViewFrame view="people" className="grid grid-cols-[minmax(0,22rem)_minmax(0,1fr)] gap-3">
      <div className="grid min-h-0 gap-3" style={{ gridTemplateRows: `repeat(${Math.min(people.length, 4)}, minmax(0, 1fr))` }} data-tour="people-cards">
        {people.slice(0, 4).map((person) => (
          <PersonCard
            key={person.id}
            person={person}
            roomName={roomName}
            source={thermalSource}
            previousLatent={recent && result?.response.intent.person === person.id ? result.response.before.latent : undefined}
            onChanged={refresh}
          />
        ))}
      </div>
      <div className="grid min-h-0 min-w-0 grid-rows-[minmax(0,1fr)_auto] gap-3">
        <ConflictStage
          decision={decision}
          people={people}
          rooms={rooms}
          stage={stage}
          ghost={ghost}
          scenarioBlocked={mode === "replay" ? REPLAY_REASON : null}
          onStage={(next) => {
            setPicked(next);
            setDimension(next.dimension);
          }}
          onScenario={scenario}
        />
        <ChatCalibration
          people={people}
          speaker={speaker}
          whereabouts={speakerRoom ? (speakerRoom === "away" ? "out of the house" : `in the ${roomName(speakerRoom).toLowerCase()}`) : "somewhere"}
          result={result}
          busy={chat.busy}
          error={chat.error}
          blocked={canChat ? null : REPLAY_REASON}
          source={parserSource}
          onSpeaker={setSpeakerId}
          onSend={send}
        />
      </div>
    </ViewFrame>
  );
}
