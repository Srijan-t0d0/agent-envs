import type { ReactNode } from "react";

import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "@/components/ui/resizable";
import { useMediaQuery } from "@/lib/useMediaQuery.ts";

type RunSplitViewProps = { transcript: ReactNode; evidence: ReactNode };

/** What the agent did beside the evidence; on a narrow screen, one above the other. */
export function RunSplitView({ transcript, evidence }: RunSplitViewProps) {
  const isWide = useMediaQuery("(min-width: 1024px)");
  if (!isWide) {
    return (
      <>
        <div className="h-140">{evidence}</div>
        <div className="h-[70dvh] border-t">{transcript}</div>
      </>
    );
  }
  return (
    <ResizablePanelGroup className="min-h-0 flex-1">
      <ResizablePanel defaultSize="38%" minSize="22%">
        {transcript}
      </ResizablePanel>
      <ResizableHandle withHandle aria-label="Resize transcript" />
      <ResizablePanel defaultSize="62%" minSize="35%">
        {evidence}
      </ResizablePanel>
    </ResizablePanelGroup>
  );
}
