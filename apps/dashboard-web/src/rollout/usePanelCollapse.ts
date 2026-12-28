import { useState } from "react";

const STORAGE_KEY = "dashboard.diagnosis-collapsed";
const SHORT_WINDOW_HEIGHT = 800;

/**
 * Whether the diagnosis is folded away to give the screenshot room. Until the
 * reader chooses, it is folded in short windows only.
 */
export function usePanelCollapse(): [boolean, (isCollapsed: boolean) => void] {
  const [isCollapsed, setIsCollapsed] = useState(() => {
    const savedChoice = window.localStorage.getItem(STORAGE_KEY);
    if (savedChoice !== null) return savedChoice === "true";
    return window.innerHeight < SHORT_WINDOW_HEIGHT;
  });
  const saveChoice = (choice: boolean) => {
    window.localStorage.setItem(STORAGE_KEY, String(choice));
    setIsCollapsed(choice);
  };
  return [isCollapsed, saveChoice];
}
