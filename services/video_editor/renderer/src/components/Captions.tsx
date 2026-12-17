import React, { useMemo } from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { CaptionStyleSpec, CaptionWord } from "../types";

function formatCase(text: string, mode: CaptionStyleSpec["case"]): string {
  if (mode === "upper") return text.toUpperCase();
  if (mode === "lower") return text.toLowerCase();
  if (mode === "title") {
    return text.replace(/\b\w/g, (c) => c.toUpperCase());
  }
  return text;
}

interface Cue {
  text: string;
  startFrame: number;
  endFrame: number;
}

export const Captions: React.FC<{
  styleSpec: CaptionStyleSpec;
  captions: CaptionWord[];
}> = ({ styleSpec, captions }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const cues = useMemo<Cue[]>(() => {
    if (styleSpec.mode === "none" || captions.length === 0) return [];
    if (styleSpec.mode === "word_pop") {
      return captions.map((w) => ({
        text: formatCase(w.word.trim(), styleSpec.case),
        startFrame: Math.max(0, Math.floor(w.start_s * fps)),
        endFrame: Math.max(Math.floor(w.start_s * fps) + 2, Math.ceil(w.end_s * fps)),
      }));
    }
    const grouped: Cue[] = [];
    let slice: CaptionWord[] = [];
    for (let i = 0; i < captions.length; i++) {
      const cur = captions[i];
      if (slice.length > 0) {
        const gap = cur.start_s - slice[slice.length - 1].end_s;
        if (slice.length >= 4 || gap > 0.35) {
          const startFrame = Math.max(0, Math.floor(slice[0].start_s * fps));
          const endFrame = Math.max(startFrame + 3, Math.ceil(slice[slice.length - 1].end_s * fps));
          grouped.push({
            text: formatCase(slice.map((s) => s.word.trim()).join(" "), styleSpec.case),
            startFrame,
            endFrame,
          });
          slice = [];
        }
      }
      slice.push(cur);
    }
    if (slice.length > 0) {
      const startFrame = Math.max(0, Math.floor(slice[0].start_s * fps));
      const endFrame = Math.max(startFrame + 3, Math.ceil(slice[slice.length - 1].end_s * fps));
      grouped.push({
        text: formatCase(slice.map((s) => s.word.trim()).join(" "), styleSpec.case),
        startFrame,
        endFrame,
      });
    }
    return grouped;
  }, [captions, fps, styleSpec.case, styleSpec.mode]);

  const active = cues.find((c) => frame >= c.startFrame && frame < c.endFrame);
  if (!active || !active.text) return null;

  const localFrame = frame - active.startFrame;
  const scale =
    styleSpec.animation === "pop"
      ? spring({
          frame: localFrame,
          fps,
          config: { damping: 15, stiffness: 300, mass: 0.45 },
          from: 0.88,
          to: 1.0,
        })
      : 1.0;

  const opacity =
    styleSpec.animation === "fade"
      ? interpolate(localFrame, [0, Math.min(6, Math.max(2, fps * 0.15))], [0, 1], {
          extrapolateRight: "clamp",
        })
      : 1;

  const outlineColor = styleSpec.outline_color_hex || "#111111";
  const textShadow =
    styleSpec.emphasis === "outline"
      ? [
          `-3px -3px 0 ${outlineColor}`,
          `3px -3px 0 ${outlineColor}`,
          `-3px 3px 0 ${outlineColor}`,
          `3px 3px 0 ${outlineColor}`,
          `0 4px 10px rgba(0,0,0,0.55)`,
        ].join(", ")
      : styleSpec.emphasis === "shadow"
      ? "0 5px 14px rgba(0,0,0,0.85)"
      : "none";

  const backgroundColor = styleSpec.emphasis === "pill" ? "rgba(12, 12, 16, 0.88)" : "transparent";

  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        justifyContent: "flex-start",
        alignItems: "center",
      }}
    >
      <div
        style={{
          position: "absolute",
          top: `${Math.min(84, Math.max(12, styleSpec.position_y * 100))}%`,
          transform: `translateY(-50%) scale(${scale})`,
          opacity,
          maxWidth: "84%",
          padding: styleSpec.emphasis === "pill" ? "12px 24px" : "4px 12px",
          borderRadius: styleSpec.emphasis === "pill" ? 14 : 0,
          backgroundColor,
          boxShadow: styleSpec.emphasis === "pill" ? "0 8px 24px rgba(0,0,0,0.32)" : "none",
          color: styleSpec.color_hex || "#FFFFFF",
          fontFamily: `${styleSpec.font_family || "Montserrat"}, system-ui, -apple-system, sans-serif`,
          fontWeight: 700,
          fontSize: styleSpec.font_size_px || 46,
          lineHeight: 1.18,
          textAlign: "center",
          textShadow,
          wordBreak: "break-word",
        }}
      >
        {active.text}
      </div>
    </AbsoluteFill>
  );
};
