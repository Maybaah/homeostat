import { CornerDownLeft, Search } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { useEffect, useMemo, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { buildCommands, matchCommands, type Command } from "./commands";
import { useSettings } from "./settings";

export function Keys({ keys, className }: { keys: string[]; className?: string }) {
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-1", className)}>
      {keys.map((key) => (
        <kbd key={key} className="kbd">
          {key}
        </kbd>
      ))}
    </span>
  );
}

function PaletteBody({ close }: { close: () => void }) {
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const commands = useMemo(buildCommands, []);
  const results = useMemo(() => matchCommands(commands, query), [commands, query]);
  const active = Math.min(cursor, Math.max(0, results.length - 1));

  useEffect(() => {
    list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const run = (command: Command | undefined) => {
    if (!command) return;
    close();
    command.run();
  };

  let lastGroup = "";

  return (
    <>
      <div className="flex h-14 items-center gap-3 border-b border-line px-4">
        <Search className="size-5 shrink-0 text-ink-3" aria-hidden />
        <input
          autoFocus
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setCursor(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setCursor(Math.min(results.length - 1, active + 1));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setCursor(Math.max(0, active - 1));
            } else if (event.key === "Enter") {
              event.preventDefault();
              run(results[active]);
            }
          }}
          placeholder="Go to a view, run a scenario, find a person"
          aria-label="Command"
          role="combobox"
          aria-expanded
          aria-controls="palette-results"
          aria-activedescendant={results[active] ? `palette-${results[active].id}` : undefined}
          className="h-full min-w-0 flex-1 bg-transparent text-body text-ink outline-none placeholder:text-ink-3"
        />
        <Keys keys={["Esc"]} />
      </div>
      <div ref={list} id="palette-results" role="listbox" aria-label="Commands" className="max-h-[min(26rem,60vh)] overflow-y-auto py-1.5">
        {results.length === 0 && <p className="px-4 py-6 text-label text-ink-2">Nothing matches “{query}”. Try a view name, “leak”, “speed” or “theme”.</p>}
        {results.map((command, i) => {
          const header = !query && command.group !== lastGroup;
          lastGroup = command.group;
          return (
            <div key={command.id}>
              {header && <p className="px-4 pt-2.5 pb-1 text-meta text-ink-3">{command.group}</p>}
              <button
                type="button"
                id={`palette-${command.id}`}
                role="option"
                aria-selected={i === active}
                data-index={i}
                onPointerMove={() => i !== active && setCursor(i)}
                onClick={() => run(command)}
                className={cn("relative flex h-10 w-full items-center gap-3 px-4 text-left", i === active ? "bg-hover" : "bg-transparent")}
              >
                {i === active && <span className="absolute inset-y-1.5 left-0 w-[3px] rounded-r-[2px] bg-ink" aria-hidden />}
                <span className="shrink-0 text-label font-medium text-ink">{command.label}</span>
                {query && <span className="shrink-0 text-meta text-ink-3">{command.group}</span>}
                <span className="min-w-0 flex-1 truncate text-meta text-ink-3">{command.hint}</span>
                {command.keys ? <Keys keys={command.keys} /> : i === active && <CornerDownLeft className="size-4 shrink-0 text-ink-3" aria-hidden />}
              </button>
            </div>
          );
        })}
      </div>
    </>
  );
}

export function CommandPalette() {
  const open = useSettings((s) => s.paletteOpen);
  const setPalette = useSettings((s) => s.setPalette);
  return (
    <DialogPrimitive.Root open={open} onOpenChange={setPalette}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-[70] bg-black/50 data-[state=open]:animate-in data-[state=open]:fade-in-0 duration-150" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          data-palette
          className="fixed top-[14vh] left-1/2 z-[71] w-[min(42rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-panel border border-line-strong bg-raised shadow-float outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:slide-in-from-top-2 duration-150"
        >
          <DialogPrimitive.Title className="sr-only">Command palette</DialogPrimitive.Title>
          <PaletteBody close={() => setPalette(false)} />
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
