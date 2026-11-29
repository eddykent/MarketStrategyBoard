import { Component, type ReactNode } from "react";

/** If something inside crashes, show a small message there instead of blanking the whole dashboard. */
export class ErrorBoundary extends Component<{ children: ReactNode; label?: string }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error(`[MarketStrategyBoard] ${this.props.label ?? "part of the page"} crashed:`, error);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="banner" role="alert">
          Something went wrong in {this.props.label ?? "this part of the page"}: {this.state.error.message}.{" "}
          <button className="link" onClick={() => this.setState({ error: null })}>Try again</button>
        </div>
      );
    }
    return this.props.children;
  }
}
