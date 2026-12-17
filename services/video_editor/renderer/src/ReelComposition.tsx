import React from "react";
import { AbsoluteFill, interpolate, OffthreadVideo, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { Captions } from "./components/Captions";
import { CutawayCardView } from "./components/CutawayCard";
import { TitleOverlayView } from "./components/TitleOverlay";
import { ReelRenderProps, VideoBrollOverlay } from "./types";

const BrollClipView: React.FC<{
  clip: VideoBrollOverlay;
  mediaBaseUrl: string;
}> = ({ clip, mediaBaseUrl }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const scale = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.06], {
    extrapolateRight: "clamp",
  });
  if (!clip.asset_filename) return null;
  return (
    <AbsoluteFill style={{ backgroundColor: "#000000" }}>
      <OffthreadVideo
        src={`${mediaBaseUrl}/${encodeURIComponent(clip.asset_filename)}`}
        startFrom={Math.max(0, Math.round((clip.clip_start_s || 0) * fps))}
        muted
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
          transform: `scale(${scale})`,
        }}
      />
    </AbsoluteFill>
  );
};

export const ReelComposition: React.FC<ReelRenderProps> = ({
  mediaBaseUrl,
  baseVideoFile,
  captionStyle,
  captions,
  cutawayCards,
  brollClips = [],
  titleOverlays,
}) => {
  const { fps } = useVideoConfig();
  const baseUrl = mediaBaseUrl.replace(/\/$/, "");

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000" }}>
      {/* Layer 1: Jump-cut base video + mixed speech/SFX/music audio */}
      <AbsoluteFill>
        <OffthreadVideo
          src={`${baseUrl}/${encodeURIComponent(baseVideoFile)}`}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </AbsoluteFill>

      {/* Layer 2: Muted motion B-roll clips over talking head */}
      {brollClips.map((clip) => {
        const from = Math.max(0, Math.round(clip.start_s * fps));
        const dur = Math.max(1, Math.round(clip.duration_s * fps));
        return (
          <Sequence key={clip.id} from={from} durationInFrames={dur}>
            <BrollClipView clip={clip} mediaBaseUrl={baseUrl} />
          </Sequence>
        );
      })}

      {/* Layer 3: Animated cutaway UI cards & full-bleed Ken Burns photo cards */}
      {cutawayCards.map((card) => {
        const from = Math.max(0, Math.round(card.start_s * fps));
        const dur = Math.max(1, Math.round(card.duration_s * fps));
        return (
          <Sequence key={card.id} from={from} durationInFrames={dur}>
            <CutawayCardView card={card} mediaBaseUrl={baseUrl} />
          </Sequence>
        );
      })}

      {/* Layer 4: Section / hook title overlays */}
      {titleOverlays.map((overlay, idx) => {
        const from = Math.max(0, Math.round(overlay.start_s * fps));
        const dur = Math.max(1, Math.round(overlay.duration_s * fps));
        return (
          <Sequence key={`title-${idx}`} from={from} durationInFrames={dur}>
            <TitleOverlayView overlay={overlay} />
          </Sequence>
        );
      })}

      {/* Layer 5 (always topmost): Captions */}
      <Captions styleSpec={captionStyle} captions={captions} />
    </AbsoluteFill>
  );
};
