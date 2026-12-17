import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { TitleOverlay } from "../types";

export const TitleOverlayView: React.FC<{ overlay: TitleOverlay }> = ({ overlay }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 14, stiffness: 220, mass: 0.6 },
  });
  const slideY = interpolate(enter, [0, 1], [-24, 0]);

  const shadow =
    overlay.emphasis === "outline"
      ? "-2px -2px 0 #111, 2px -2px 0 #111, -2px 2px 0 #111, 2px 2px 0 #111"
      : overlay.emphasis === "shadow"
      ? "0 4px 16px rgba(0,0,0,0.75)"
      : "none";

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div
        style={{
          position: "absolute",
          left: `${overlay.x * 100}%`,
          top: `${overlay.y * 100}%`,
          transform: `translate(-50%, calc(-50% + ${slideY}px))`,
          opacity: enter,
          maxWidth: "82%",
          padding: overlay.emphasis === "pill" ? "14px 26px" : "4px 10px",
          borderRadius: overlay.emphasis === "pill" ? 18 : 0,
          backgroundColor: overlay.emphasis === "pill" ? "rgba(15, 15, 20, 0.84)" : "transparent",
          color: overlay.color_hex || "#FFFFFF",
          fontFamily: `${overlay.font_family || "Montserrat"}, system-ui, sans-serif`,
          fontSize: overlay.font_size_px || 60,
          fontWeight: 800,
          lineHeight: 1.15,
          textAlign: "center",
          textShadow: shadow,
        }}
      >
        {overlay.text}
      </div>
    </AbsoluteFill>
  );
};
