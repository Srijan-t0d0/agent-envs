import { Fragment } from "react";

import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";

export type BreadcrumbParent = { label: string; href: string };

type BreadcrumbsProps = {
  parents: BreadcrumbParent[];
  current: string;
};

export function Breadcrumbs({ parents, current }: BreadcrumbsProps) {
  return (
    <Breadcrumb>
      <BreadcrumbList>
        {parents.map(({ label, href }) => (
          <Fragment key={href}>
            <BreadcrumbItem>
              <BreadcrumbLink href={href}>{label}</BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
          </Fragment>
        ))}
        <BreadcrumbItem>
          <BreadcrumbPage>{current}</BreadcrumbPage>
        </BreadcrumbItem>
      </BreadcrumbList>
    </Breadcrumb>
  );
}
