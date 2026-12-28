import { type ReactNode, useState } from "react";

import type { ScreenRegion } from "@/client/types.gen.ts";

type ScreenOverlayProps = {
  imageUrl: string;
  description: string;
  children?: ReactNode;
};

/**
 * A screenshot with marks drawn in its own pixels. Image and marks share one SVG,
 * so they stay aligned at any size.
 */
export function ScreenOverlay({
  imageUrl,
  description,
  children,
}: ScreenOverlayProps) {
  const [imageSize, setImageSize] = useState({ width: 1280, height: 720 });
  return (
    <>
      <img
        className="hidden"
        src={imageUrl}
        alt=""
        onLoad={({ currentTarget }) =>
          setImageSize({
            width: currentTarget.naturalWidth,
            height: currentTarget.naturalHeight,
          })
        }
      />
      <svg
        role="img"
        aria-label={description}
        viewBox={`0 0 ${imageSize.width} ${imageSize.height}`}
        preserveAspectRatio="xMidYMin meet"
        className="absolute inset-0 size-full"
      >
        <image
          href={imageUrl}
          width={imageSize.width}
          height={imageSize.height}
        />
        {children}
      </svg>
    </>
  );
}

export function ChangedRegionMark({ region }: { region: ScreenRegion }) {
  return (
    <rect
      x={region.left}
      y={region.top}
      width={region.width}
      height={region.height}
      rx={4}
      className="fill-none stroke-blue-500"
      strokeWidth={3}
      strokeDasharray="10 6"
    />
  );
}
