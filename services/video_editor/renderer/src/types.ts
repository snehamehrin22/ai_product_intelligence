export interface CaptionStyleSpec {
  mode: "word_pop" | "phrase" | "none";
  font_family: string;
  color_hex: string;
  highlight_color_hex: string;
  outline_color_hex: string;
  emphasis: "none" | "outline" | "shadow" | "pill";
  animation: "static" | "pop" | "fade" | "typewriter";
  position_y: number;
  font_size_px: number;
  case: "upper" | "lower" | "title" | "original";
}

export interface CaptionWord {
  word: string;
  start_s: number;
  end_s: number;
}

export interface CutawayCard {
  id: string;
  card_type:
    | "photo_card"
    | "photo_fullbleed"
    | "stat_card"
    | "comparison_card"
    | "notification_card"
    | "checklist_card"
    | "intro_badge_card"
    | "collage_grid_card";
  start_s: number;
  duration_s: number;
  background_hex: string;
  title: string;
  subtitle?: string;
  stat_value?: string;
  badge_text?: string;
  items?: string[];
  title_color_hex: string;
  title_font_family: string;
  title_size_px: number;
  title_y: number;
  asset_filename?: string | null;
  collage_filenames?: string[];
  show_star_doodle: boolean;
}

export interface VideoBrollOverlay {
  id: string;
  start_s: number;
  duration_s: number;
  clip_start_s: number;
  asset_filename?: string | null;
}

export interface TitleOverlay {
  text: string;
  start_s: number;
  duration_s: number;
  color_hex: string;
  font_family: string;
  font_size_px: number;
  x: number;
  y: number;
  emphasis: "none" | "outline" | "shadow" | "pill";
}

export type ReelRenderProps = {
  mediaBaseUrl: string;
  baseVideoFile: string;
  durationInSeconds: number;
  width: number;
  height: number;
  fps: number;
  captionStyle: CaptionStyleSpec;
  captions: CaptionWord[];
  cutawayCards: CutawayCard[];
  brollClips?: VideoBrollOverlay[];
  titleOverlays: TitleOverlay[];
};

export type CardRenderProps = {
  mediaBaseUrl: string;
  card: CutawayCard;
  width: number;
  height: number;
  fps: number;
};
