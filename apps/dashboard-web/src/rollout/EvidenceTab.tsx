import type { ReactNode } from "react";

import { TabsContent, TabsList } from "@/components/ui/tabs";

export function EvidenceTabsList({ children }: { children: ReactNode }) {
  return (
    <TabsList
      variant="line"
      className="w-full justify-start overflow-x-auto overflow-y-hidden border-b px-2 *:flex-none"
    >
      {children}
    </TabsList>
  );
}

type EvidenceTabProps = { name: string; children: ReactNode };

export function EvidenceTab({ name, children }: EvidenceTabProps) {
  return (
    <TabsContent value={name} className="min-h-0 overflow-y-auto p-3">
      {children}
    </TabsContent>
  );
}
