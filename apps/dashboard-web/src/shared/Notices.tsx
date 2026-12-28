import { CircleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export function Notice({ children }: { children: ReactNode }) {
  return (
    <Alert>
      <CircleAlert />
      <AlertDescription className="min-w-0">{children}</AlertDescription>
    </Alert>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <p className="p-6 text-center text-sm text-muted-foreground">{children}</p>
  );
}

/** What to show while a request is running or after it failed; nothing once it worked. */
export function RequestNotice({
  subject,
  isLoaded,
  problem,
  onRetry,
}: {
  subject: string;
  isLoaded: boolean;
  problem: string | undefined;
  onRetry: () => void;
}) {
  if (problem !== undefined) {
    return (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertDescription className="flex items-center gap-3">
          {problem}
          <Button size="sm" variant="outline" onClick={onRetry}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  }
  if (isLoaded) return null;
  return (
    <div
      className="space-y-2 p-4"
      role="status"
      aria-label={`Loading ${subject}`}
    >
      <Skeleton className="h-5 w-1/3" />
      <Skeleton className="h-5 w-2/3" />
      <Skeleton className="h-5 w-1/2" />
    </div>
  );
}
