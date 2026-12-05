import type { TwinTriggerRequest } from "@hackathon418/shared";
import { Coffee, DoorClosed, Droplets, PersonStanding, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { engine, usePeople } from "@/data";
import { REPLAY_REASON, useSenses, useSupports } from "./state";

type Trigger = { id: string; label: string; icon: LucideIcon; done: string; body: (person: string | null) => TwinTriggerRequest };

const TRIGGERS: Trigger[] = [
  { id: "kettle", label: "Kettle", icon: Coffee, done: "Kettle switched on in the kitchen", body: () => ({ kind: "appliance", appliance: "kettle", on: true, durationS: 180, room: "kitchen" }) },
  { id: "tap", label: "Tap", icon: Droplets, done: "Water running in the kitchen", body: () => ({ kind: "water", room: "kitchen", on: true, durationS: 60 }) },
  { id: "door", label: "Door slam", icon: DoorClosed, done: "Door slammed in the hall", body: () => ({ kind: "sound", sound: "door_slam", room: "hall" }) },
  { id: "fall", label: "Fall", icon: PersonStanding, done: "Fall staged", body: (person) => ({ kind: "fall", ...(person ? { person } : {}) }) },
];

export function Triggers() {
  const can = useSupports("POST", "/twin/trigger");
  const person = useSenses((s) => s.person);
  const people = usePeople();
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (!note) return;
    const timer = setTimeout(() => setNote(null), 4000);
    return () => clearTimeout(timer);
  }, [note]);

  const fire = async (trigger: Trigger) => {
    setBusy(trigger.id);
    try {
      await engine.post("/twin/trigger", trigger.body(person));
      const who = people.find((p) => p.id === person)?.name;
      setNote({ text: trigger.id === "fall" && who ? `Fall staged for ${who}` : trigger.done, bad: false });
    } catch (cause) {
      setNote({ text: cause instanceof Error ? cause.message : "The engine did not accept that.", bad: true });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div data-tour="senses-triggers" className="flex items-center gap-2" title={can ? undefined : REPLAY_REASON}>
      <span role="status" className={note?.bad ? "text-meta text-crit" : "text-meta text-ink-2"}>
        {note?.text ?? (can ? "Make it happen in the twin:" : "Triggers need the engine (this is a recording)")}
      </span>
      {TRIGGERS.map((trigger) => (
        <Button key={trigger.id} size="sm" disabled={!can || busy === trigger.id} onClick={() => void fire(trigger)} data-tour={`senses-trigger-${trigger.id}`}>
          <trigger.icon aria-hidden />
          {trigger.label}
        </Button>
      ))}
    </div>
  );
}
