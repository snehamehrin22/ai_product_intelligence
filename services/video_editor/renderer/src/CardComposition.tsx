import React from "react";
import { CutawayCardView } from "./components/CutawayCard";
import { CardRenderProps } from "./types";

export const CardComposition: React.FC<CardRenderProps> = ({ mediaBaseUrl, card }) => {
  return <CutawayCardView card={card} mediaBaseUrl={mediaBaseUrl.replace(/\/$/, "")} />;
};
