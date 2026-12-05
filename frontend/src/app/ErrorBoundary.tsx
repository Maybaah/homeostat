import { RotateCw } from "lucide-react";
import { Component, type ErrorInfo, type ReactNode } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { PulseLine } from "./Mark";

type Props = { name: string; children: ReactNode };
type State = { error: Error | null; attempt: number };

export class ViewErrorBoundary extends Component<Props, State> {
  state: State = { error: null, attempt: 0 };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(`[${this.props.name}] view failed`, error, info.componentStack);
  }

  render(): ReactNode {
    const { error, attempt } = this.state;
    if (!error) return <div key={attempt} className="contents">{this.props.children}</div>;
    return (
      <div className="grid h-full min-h-[24rem] place-items-center p-4" role="alert" data-view-error>
        <div className="flex w-[min(40rem,100%)] flex-col gap-4 rounded-panel border border-line bg-well p-6">
          <PulseLine className="h-10 w-full text-crit" />
          <div>
            <h1 className="text-view font-[650] tracking-[-0.01em] text-ink">{this.props.name} stopped drawing</h1>
            <p className="mt-2 text-body text-ink-2">
              This view hit an error and was taken off screen. The rest of the home keeps running, and nothing was lost: the engine holds the state.
            </p>
            <p className="readout mt-3 max-h-20 overflow-hidden rounded-tag bg-ground px-3 py-2 text-meta text-ink-3">{error.message || String(error)}</p>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="primary" onClick={() => this.setState({ error: null, attempt: attempt + 1 })}>
              <RotateCw />
              Reload this view
            </Button>
            <Button asChild>
              <Link to="/">Go to Home</Link>
            </Button>
          </div>
        </div>
      </div>
    );
  }
}

export function NotFound() {
  return (
    <div className="view-enter grid h-full min-h-[24rem] place-items-center p-4" data-not-found>
      <div className="flex w-[min(40rem,100%)] flex-col gap-4">
        <p className="readout text-readout-lg font-medium text-ink-3">404</p>
        <PulseLine className="h-10 w-full text-ink-3" draw />
        <div>
          <h1 className="text-view font-[650] tracking-[-0.01em] text-ink">No room at this address</h1>
          <p className="mt-2 text-body text-ink-2">
            The home has seven views and this is not one of them. Press <kbd className="kbd">Ctrl K</kbd> to jump anywhere, or start from the plan of the house.
          </p>
        </div>
        <div>
          <Button variant="primary" asChild>
            <Link to="/">Go to Home</Link>
          </Button>
        </div>
      </div>
    </div>
  );
}
