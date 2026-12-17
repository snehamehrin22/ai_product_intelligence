import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { CardComposition } from "./CardComposition";
import { ReelComposition } from "./ReelComposition";
import { CardRenderProps, ReelRenderProps } from "./types";

const defaultProps: ReelRenderProps = {
  mediaBaseUrl: "http://127.0.0.1:8000",
  baseVideoFile: "base_cut.mp4",
  durationInSeconds: 5,
  width: 1080,
  height: 1920,
  fps: 30,
  captionStyle: {
    mode: "word_pop",
    font_family: "Montserrat",
    color_hex: "#FFFFFF",
    highlight_color_hex: "#FFFFFF",
    outline_color_hex: "#111111",
    emphasis: "outline",
    animation: "pop",
    position_y: 0.76,
    font_size_px: 64,
    case: "lower",
  },
  captions: [],
  cutawayCards: [],
  brollClips: [],
  titleOverlays: [],
};

const defaultCardProps: CardRenderProps = {
  mediaBaseUrl: "http://127.0.0.1:8000",
  width: 1080,
  height: 1920,
  fps: 30,
  card: {
    id: "preview",
    card_type: "stat_card",
    start_s: 0,
    duration_s: 2.5,
    background_hex: "#EBF2EF",
    title: "Preview Card",
    title_color_hex: "#111827",
    title_font_family: "Montserrat",
    title_size_px: 64,
    title_y: 0.2,
    show_star_doodle: false,
  },
};

const calculateMetadata: CalculateMetadataFunction<ReelRenderProps> = ({ props }) => {
  const fps = Number(props.fps) || 30;
  const durationInFrames = Math.max(1, Math.round((Number(props.durationInSeconds) || 1) * fps));
  return {
    durationInFrames,
    fps,
    width: Number(props.width) || 1080,
    height: Number(props.height) || 1920,
  };
};

const calculateCardMetadata: CalculateMetadataFunction<CardRenderProps> = ({ props }) => {
  const fps = Number(props.fps) || 30;
  const dur = Number(props.card?.duration_s) || 2;
  return {
    durationInFrames: Math.max(1, Math.round(dur * fps)),
    fps,
    width: Number(props.width) || 1080,
    height: Number(props.height) || 1920,
  };
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ReelComposition"
        component={ReelComposition}
        durationInFrames={150}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultProps}
        calculateMetadata={calculateMetadata}
      />
      <Composition
        id="CardComposition"
        component={CardComposition}
        durationInFrames={75}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultCardProps}
        calculateMetadata={calculateCardMetadata}
      />
    </>
  );
};
