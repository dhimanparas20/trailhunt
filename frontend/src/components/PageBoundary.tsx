/** Loading and failure states around a code-split page. */

import { Component, Suspense, type ReactNode } from "react";

import { Button, EmptyState, Skeleton } from "./ui";

export function PageLoading() {
  return (
    <div role="status" aria-label="Loading page" className="mx-auto flex min-h-[60vh] w-full max-w-6xl flex-col gap-4 px-4 pt-24">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-28" />
      <Skeleton className="h-72" />
    </div>
  );
}

class LoadError extends Component<{ resetKey: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidUpdate(previous: { resetKey: string }) {
    if (this.state.failed && previous.resetKey !== this.props.resetKey) this.setState({ failed: false });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-4 px-4 py-24">
        <EmptyState title="This page didn't load" note="Check your connection, then try again." />
        <Button variant="primary" onClick={() => window.location.reload()}>
          Reload
        </Button>
      </div>
    );
  }
}

export function PageBoundary({ resetKey, children }: { resetKey: string; children: ReactNode }) {
  return (
    <LoadError resetKey={resetKey}>
      <Suspense key={resetKey} fallback={<PageLoading />}>
        {children}
      </Suspense>
    </LoadError>
  );
}
