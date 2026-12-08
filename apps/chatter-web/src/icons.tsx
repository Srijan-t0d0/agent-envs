import type { ReactNode } from "react";

export type IconName =
  | "focus"
  | "back"
  | "forward"
  | "clock"
  | "search"
  | "help"
  | "home"
  | "chat"
  | "bell"
  | "files"
  | "apps"
  | "settings"
  | "chevron"
  | "compose"
  | "copy"
  | "headphones"
  | "directory"
  | "star"
  | "lock"
  | "hash"
  | "plus"
  | "people"
  | "more"
  | "emoji"
  | "todo"
  | "send";
const paths: Record<IconName, ReactNode> = {
  focus: (
    <>
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  back: <path d="m13 5-7 7 7 7M6 12h15" />,
  forward: <path d="m11 5 7 7-7 7M18 12H3" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 6v6l4 2" />
    </>
  ),
  search: (
    <>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="m16 16 5 5" />
    </>
  ),
  help: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M9 9a3 3 0 0 1 6 0c0 2-3 2-3 4m0 3v.1" />
    </>
  ),
  home: (
    <>
      <path d="m3 11 9-8 9 8M6 9v12h12V9M10 21v-7h4v7" />
    </>
  ),
  chat: <path d="M4 4h16v12H9l-5 4V4Z" />,
  bell: <path d="M5 17h14l-2-4V9a5 5 0 0 0-10 0v4l-2 4Zm5 3h4" />,
  files: (
    <>
      <rect x="7" y="3" width="14" height="16" rx="2" />
      <path d="M3 7v14h14M11 7h6M11 11h6" />
    </>
  ),
  apps: (
    <>
      <rect x="3" y="3" width="6" height="6" rx="1" />
      <rect x="15" y="3" width="6" height="6" rx="1" />
      <rect x="3" y="15" width="6" height="6" rx="1" />
      <rect x="15" y="15" width="6" height="6" rx="1" />
    </>
  ),
  settings: (
    <>
      <path d="m9 3-1 3-3 1v3l-2 2 2 2v3l3 1 1 3h6l1-3 3-1v-3l2-2-2-2V7l-3-1-1-3H9Z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  chevron: <path d="m7 10 5 5 5-5" />,
  compose: (
    <>
      <path d="M10 4H4v16h16v-6M9 15l2-6 9-7 3 3-9 8-5 2Z" />
    </>
  ),
  copy: (
    <>
      <rect x="8" y="8" width="12" height="13" rx="2" />
      <path d="M16 8V3H3v13h5" />
    </>
  ),
  headphones: (
    <>
      <path d="M4 14v-3a8 8 0 0 1 16 0v3" />
      <rect x="3" y="12" width="4" height="8" rx="1" />
      <rect x="17" y="12" width="4" height="8" rx="1" />
    </>
  ),
  directory: (
    <>
      <rect x="5" y="3" width="15" height="18" rx="2" />
      <path d="M2 7h5M2 12h5M2 17h5M11 8h5M11 12h5M11 16h5" />
    </>
  ),
  star: <path d="m12 2 3 6.5 7 1-5 5 1 7-6-3.5-6 3.5 1-7-5-5 7-1L12 2Z" />,
  lock: (
    <>
      <rect x="5" y="10" width="14" height="11" rx="2" />
      <path d="M8 10V6a4 4 0 0 1 8 0v4" />
    </>
  ),
  hash: <path d="M9 3 5 21M18 3l-4 18M3 9h18M2 16h18" />,
  plus: <path d="M12 4v16M4 12h16" />,
  people: (
    <>
      <circle cx="12" cy="7" r="4" />
      <path d="M4 21v-3a8 8 0 0 1 16 0v3H4Z" />
    </>
  ),
  more: (
    <>
      <circle cx="12" cy="4" r=".8" />
      <circle cx="12" cy="12" r=".8" />
      <circle cx="12" cy="20" r=".8" />
    </>
  ),
  emoji: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 9h.1M16 9h.1M7 14q5 7 10 0" />
    </>
  ),
  todo: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12 3 3 5-6" />
    </>
  ),
  send: <path d="m3 3 19 9-19 9 4-9-4-9Zm4 9h15" />,
};
export function Icon({ name }: { name: IconName }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name]}
    </svg>
  );
}
export function Unavailable({
  name,
  className = "",
  children,
}: {
  name: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      disabled
      className={`unavailable ${className}`}
      aria-label={`${name} (not available)`}
      title={`${name} is not available in this slice`}
    >
      {children}
    </button>
  );
}
