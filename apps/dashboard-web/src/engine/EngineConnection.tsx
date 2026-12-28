import { createContext, type ReactNode, useContext } from "react";

import { getEngineConnection } from "@/client/sdk.gen.ts";
import { useRequest } from "@/lib/useRequest.ts";

const EngineConnectionContext = createContext(false);

/** Asks once whether the dashboard was started with --engine. */
export function EngineConnectionProvider({
  children,
}: {
  children: ReactNode;
}) {
  const { body } = useRequest("engine", () => getEngineConnection());
  return (
    <EngineConnectionContext value={body?.is_connected ?? false}>
      {children}
    </EngineConnectionContext>
  );
}

export function useIsEngineConnected(): boolean {
  return useContext(EngineConnectionContext);
}
