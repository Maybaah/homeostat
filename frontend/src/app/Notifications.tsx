import { Bell, BellRing, Check, CircleCheck, Info, OctagonAlert, TriangleAlert, X, type LucideIcon } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { formatClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import { layoutTransition } from "@/motion";
import { openTrace } from "@/trace";
import { useNotices, type Notice, type NoticeSeverity } from "./notices";

const SEVERITY: Record<NoticeSeverity, { icon: LucideIcon; word: string; ink: string; wash: string; edge: string }> = {
  crit: { icon: OctagonAlert, word: "Alert", ink: "text-crit", wash: "bg-crit-wash", edge: "border-crit" },
  warn: { icon: TriangleAlert, word: "Warning", ink: "text-warn", wash: "bg-warn-wash", edge: "border-warn" },
  good: { icon: CircleCheck, word: "Done", ink: "text-good", wash: "bg-good-wash", edge: "border-good" },
  info: { icon: Info, word: "Note", ink: "text-ink-2", wash: "bg-raised", edge: "border-line-strong" },
};

const TOAST_MS: Record<NoticeSeverity, number> = { crit: 0, warn: 14_000, good: 8000, info: 8000 };
const MAX_TOASTS = 3;

function Toast({ notice }: { notice: Notice }) {
  const { dismissToast, acknowledge } = useNotices.getState();
  const style = SEVERITY[notice.severity];
  const lasts = TOAST_MS[notice.severity];

  useEffect(() => {
    if (!lasts) return;
    const timer = window.setTimeout(() => dismissToast(notice.id), lasts);
    return () => window.clearTimeout(timer);
  }, [notice.id, lasts, dismissToast]);

  return (
    <motion.li
      layout
      initial={{ opacity: 0, x: 24 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 24 }}
      transition={layoutTransition}
      role={notice.severity === "crit" ? "alert" : "status"}
      data-toast={notice.severity}
      className={cn("pointer-events-auto flex w-[24rem] max-w-[calc(100vw-2rem)] gap-3 rounded-panel border border-l-4 bg-raised p-3 pr-2 shadow-float", style.edge)}
    >
      <style.icon className={cn("mt-0.5 size-5 shrink-0", style.ink)} aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="flex items-baseline gap-2">
          <span className="text-label font-semibold text-ink">{notice.title}</span>
          <span className="readout text-meta text-ink-3">{formatClock(notice.t)}</span>
        </p>
        {notice.body && <p className="text-label text-ink-2">{notice.body}</p>}
        <div className="mt-2 flex items-center gap-2">
          {notice.traceId && (
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                openTrace(notice.traceId!);
                dismissToast(notice.id);
              }}
            >
              See why
            </Button>
          )}
          {!notice.acknowledged && (
            <Button size="sm" onClick={() => acknowledge(notice.id)}>
              <Check />
              Acknowledge
            </Button>
          )}
        </div>
      </div>
      <button
        type="button"
        aria-label="Dismiss"
        title="Dismiss (stays in the bell)"
        onClick={() => dismissToast(notice.id)}
        className="grid size-7 shrink-0 place-items-center rounded-control text-ink-3 hover:bg-hover hover:text-ink"
      >
        <X className="size-4" />
      </button>
    </motion.li>
  );
}

export function Toaster() {
  const toasts = useNotices((s) => s.items).filter((n) => n.toast).slice(0, MAX_TOASTS);
  return (
    <ol aria-label="Notifications" className="pointer-events-none fixed top-[4.75rem] right-4 z-[60] flex flex-col items-end gap-2">
      <AnimatePresence initial={false} mode="popLayout">
        {toasts.map((notice) => (
          <Toast key={notice.id} notice={notice} />
        ))}
      </AnimatePresence>
    </ol>
  );
}

function HistoryRow({ notice }: { notice: Notice }) {
  const style = SEVERITY[notice.severity];
  const { acknowledge } = useNotices.getState();
  return (
    <motion.li layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex gap-3 border-t border-line-soft px-4 py-2.5 first:border-t-0">
      <style.icon className={cn("mt-0.5 size-[1.125rem] shrink-0", notice.acknowledged ? "text-ink-3" : style.ink)} aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="flex items-baseline gap-2">
          <span className={cn("truncate text-label font-semibold", notice.acknowledged ? "text-ink-2" : "text-ink")}>{notice.title}</span>
          <span className="readout shrink-0 text-meta text-ink-3">{formatClock(notice.t)}</span>
        </p>
        {notice.body && <p className="truncate text-meta text-ink-2">{notice.body}</p>}
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {notice.traceId && (
          <Button size="sm" variant="quiet" onClick={() => openTrace(notice.traceId!)}>
            See why
          </Button>
        )}
        {!notice.acknowledged && (
          <Tooltip content="Acknowledge">
            <Button size="icon-sm" variant="outline" aria-label={`Acknowledge ${notice.title}`} onClick={() => acknowledge(notice.id)}>
              <Check />
            </Button>
          </Tooltip>
        )}
      </div>
    </motion.li>
  );
}

export function NotificationBell() {
  const items = useNotices((s) => s.items);
  const unread = items.filter((n) => !n.read).length;
  const open = items.filter((n) => !n.acknowledged).length;
  const { markRead, acknowledgeAll, dismissToasts } = useNotices.getState();
  const label = unread > 0 ? `Notifications, ${unread} unread` : "Notifications";

  return (
    <Popover onOpenChange={(isOpen) => (isOpen ? dismissToasts() : markRead())}>
      <Tooltip content={open > 0 ? `${open} waiting to be acknowledged` : "What the home flagged"}>
        <PopoverTrigger asChild>
          <Button variant="quiet" size="icon" aria-label={label} className="relative" data-bell>
            {open > 0 ? <BellRing /> : <Bell />}
            <AnimatePresence>
              {unread > 0 && (
                <motion.span
                  key="count"
                  initial={{ scale: 0 }}
                  animate={{ scale: 1 }}
                  exit={{ scale: 0 }}
                  className="readout absolute -top-0.5 -right-0.5 grid h-5 min-w-5 place-items-center rounded-control bg-crit px-1 text-meta leading-none font-semibold text-ink-inverse"
                >
                  {unread}
                </motion.span>
              )}
            </AnimatePresence>
          </Button>
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent align="end" className="w-[27rem] p-0" data-bell-panel>
        <header className="flex items-center gap-3 px-4 py-3">
          <h2 className="flex-1 text-title font-semibold text-ink">Notifications</h2>
          {open > 0 && (
            <Button size="sm" onClick={acknowledgeAll}>
              <Check />
              Acknowledge all
            </Button>
          )}
        </header>
        {items.length === 0 ? (
          <p className="border-t border-line-soft px-4 py-5 text-label text-ink-2">
            Nothing yet. A leak, a fall, a smoke alarm or a new device will show here. Try the Leak scenario from the command palette.
          </p>
        ) : (
          <ol className="max-h-[22rem] overflow-y-auto border-t border-line-soft">
            <AnimatePresence initial={false}>
              {items.slice(0, 12).map((notice) => (
                <HistoryRow key={notice.id} notice={notice} />
              ))}
            </AnimatePresence>
          </ol>
        )}
      </PopoverContent>
    </Popover>
  );
}
