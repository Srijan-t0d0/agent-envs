import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { useIsEngineConnected } from "@/engine/EngineConnection.tsx";
import { HOME_HREF, JOBS_HREF, QUEUE_HREF } from "@/lib/route.ts";

import { type BreadcrumbParent, Breadcrumbs } from "./Breadcrumbs.tsx";

type ListPageProps = {
  /** Which way into the rollouts this page belongs to. */
  section: "environments" | "jobs" | "queue";
  parents?: BreadcrumbParent[];
  title: string;
  /** Beside the title, such as a state or a filter. */
  aside?: ReactNode;
  /** For charts, which gain from every pixel of a large screen. */
  isWide?: boolean;
  children: ReactNode;
};

/** The frame every page but a rollout shares: navigation, path, title, contents. */
export function ListPage({
  section,
  parents,
  title,
  aside,
  isWide = false,
  children,
}: ListPageProps) {
  const isEngineConnected = useIsEngineConnected();
  return (
    <main
      className={`mx-auto space-y-6 p-6 ${isWide ? "max-w-screen-2xl" : "max-w-6xl"}`}
    >
      <nav aria-label="Sections" className="flex gap-1">
        <SectionLink href={HOME_HREF} isCurrent={section === "environments"}>
          Environments
        </SectionLink>
        <SectionLink href={JOBS_HREF} isCurrent={section === "jobs"}>
          Jobs
        </SectionLink>
        {isEngineConnected && (
          <SectionLink href={QUEUE_HREF} isCurrent={section === "queue"}>
            Queue
          </SectionLink>
        )}
      </nav>
      <div className="space-y-2">
        {parents && <Breadcrumbs parents={parents} current={title} />}
        <header className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold">{title}</h1>
          {aside}
        </header>
      </div>
      {children}
    </main>
  );
}

function SectionLink({
  href,
  isCurrent,
  children,
}: {
  href: string;
  isCurrent: boolean;
  children: ReactNode;
}) {
  return (
    <Button asChild size="sm" variant={isCurrent ? "secondary" : "ghost"}>
      <a href={href} aria-current={isCurrent ? "page" : undefined}>
        {children}
      </a>
    </Button>
  );
}
