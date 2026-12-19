import React from "react";
import { AbsoluteFill, Img, interpolate, OffthreadVideo, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { CutawayCard } from "../types";

const isVideoAsset = (filename?: string | null): boolean =>
  Boolean(filename && /\.(mp4|mov|m4v|webm)$/i.test(filename));

const WHITE_OUTLINE_SHADOW =
  "-3px -3px 0 #111111, 3px -3px 0 #111111, -3px 3px 0 #111111, 3px 3px 0 #111111, " +
  "0 -3px 0 #111111, 0 3px 0 #111111, -3px 0 0 #111111, 3px 0 0 #111111, " +
  "0 6px 16px rgba(0,0,0,0.22)";

const MediaFill: React.FC<{
  filename: string;
  mediaBaseUrl: string;
  scale?: number;
}> = ({ filename, mediaBaseUrl, scale = 1.0 }) => {
  const src = `${mediaBaseUrl}/${encodeURIComponent(filename)}`;
  const style: React.CSSProperties = {
    width: "100%",
    height: "100%",
    objectFit: "cover",
    transform: `scale(${scale})`,
  };
  if (isVideoAsset(filename)) {
    return <OffthreadVideo src={src} muted style={style} />;
  }
  return <Img src={src} style={style} />;
};

const GridBackdrop: React.FC<{ bgHex: string }> = ({ bgHex }) => (
  <AbsoluteFill
    style={{
      backgroundColor: bgHex || "#EBF2EF",
      backgroundImage:
        "radial-gradient(rgba(17, 24, 39, 0.08) 1.5px, transparent 1.5px)",
      backgroundSize: "34px 34px",
    }}
  />
);

export const CutawayCardView: React.FC<{
  card: CutawayCard;
  mediaBaseUrl: string;
}> = ({ card, mediaBaseUrl }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const enterSpring = spring({
    frame,
    fps,
    config: { damping: 14, stiffness: 190, mass: 0.7 },
  });
  const slideY = interpolate(enterSpring, [0, 1], [48, 0]);
  const fadeOut = interpolate(
    frame,
    [Math.max(0, durationInFrames - 6), Math.max(1, durationInFrames)],
    [1, 0.92],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  // 1. Full-bleed Ken Burns B-roll photo
  if (card.card_type === "photo_fullbleed" && card.asset_filename) {
    const scale = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.1], {
      extrapolateRight: "clamp",
    });
    const driftX = interpolate(frame, [0, Math.max(1, durationInFrames)], [-14, 14], {
      extrapolateRight: "clamp",
    });
    return (
      <AbsoluteFill style={{ backgroundColor: "#0B0D12", opacity: fadeOut }}>
        <Img
          src={`${mediaBaseUrl}/${encodeURIComponent(card.asset_filename)}`}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform: `scale(${scale}) translateX(${driftX}px)`,
          }}
        />
        {/* Subtle bottom scrim so bottom pill captions stay ultra-legible */}
        <AbsoluteFill
          style={{
            background:
              "linear-gradient(180deg, rgba(0,0,0,0.22) 0%, rgba(0,0,0,0) 30%, rgba(0,0,0,0) 65%, rgba(0,0,0,0.55) 100%)",
          }}
        />
        {(card.badge_text || card.title) && (
          <div
            style={{
              position: "absolute",
              top: "12%",
              left: "50%",
              transform: `translate(-50%, ${slideY}px)`,
              opacity: enterSpring,
              backgroundColor: "rgba(15, 17, 23, 0.84)",
              color: "#FFFFFF",
              padding: "14px 30px",
              borderRadius: 999,
              fontFamily: "Montserrat, system-ui, sans-serif",
              fontSize: 34,
              fontWeight: 700,
              letterSpacing: 0.4,
              boxShadow: "0 12px 30px rgba(0,0,0,0.28)",
              whiteSpace: "nowrap",
            }}
          >
            {card.badge_text || card.title}
          </div>
        )}
      </AbsoluteFill>
    );
  }

  // 2. Animated Stat Card
  if (card.card_type === "stat_card") {
    const barProgress = spring({
      frame: Math.max(0, frame - 6),
      fps,
      config: { damping: 16, stiffness: 140 },
    });
    const statScale = spring({
      frame: Math.max(0, frame - 3),
      fps,
      config: { damping: 11, stiffness: 220, mass: 0.6 },
    });
    return (
      <AbsoluteFill style={{ opacity: fadeOut }}>
        <GridBackdrop bgHex={card.background_hex} />
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: "0 90px",
          }}
        >
          {card.badge_text ? (
            <div
              style={{
                backgroundColor: "#111827",
                color: "#FFFFFF",
                padding: "10px 26px",
                borderRadius: 999,
                fontFamily: "Montserrat, system-ui, sans-serif",
                fontSize: 28,
                fontWeight: 700,
                letterSpacing: 1.4,
                marginBottom: 34,
                transform: `translateY(${slideY}px)`,
                opacity: enterSpring,
              }}
            >
              {card.badge_text.toUpperCase()}
            </div>
          ) : null}

          <div
            style={{
              backgroundColor: "#FFFFFF",
              borderRadius: 36,
              padding: "64px 54px",
              width: "100%",
              boxShadow: "0 24px 60px rgba(17, 24, 39, 0.12)",
              border: "2px solid rgba(17, 24, 39, 0.06)",
              textAlign: "center",
              transform: `translateY(${slideY}px)`,
              opacity: enterSpring,
            }}
          >
            <div
              style={{
                color: card.title_color_hex || "#111827",
                fontFamily: `${card.title_font_family || "Montserrat"}, system-ui, sans-serif`,
                fontSize: Math.min(58, card.title_size_px || 52),
                fontWeight: 700,
                lineHeight: 1.18,
                marginBottom: 24,
              }}
            >
              {card.title}
            </div>

            {card.stat_value ? (
              <div
                style={{
                  color: "#15803D",
                  fontFamily: "Montserrat, system-ui, sans-serif",
                  fontSize: 104,
                  fontWeight: 900,
                  lineHeight: 1.05,
                  transform: `scale(${interpolate(statScale, [0, 1], [0.72, 1])})`,
                  marginBottom: 22,
                }}
              >
                {card.stat_value}
              </div>
            ) : null}

            <div
              style={{
                height: 8,
                width: `${barProgress * 76}%`,
                backgroundColor: "#16A34A",
                borderRadius: 999,
                margin: "0 auto 24px auto",
              }}
            />

            {card.subtitle ? (
              <div
                style={{
                  color: "#4B5563",
                  fontFamily: "Montserrat, system-ui, sans-serif",
                  fontSize: 38,
                  fontWeight: 500,
                  lineHeight: 1.32,
                }}
              >
                {card.subtitle}
              </div>
            ) : null}
          </div>
        </AbsoluteFill>
      </AbsoluteFill>
    );
  }

  // 3. Animated Comparison Card (Old vs New)
  if (card.card_type === "comparison_card") {
    const items = (card.items && card.items.length > 0 ? card.items : ["Old: Points & stamps", "New: Personal recognition"]).slice(0, 3);
    return (
      <AbsoluteFill style={{ opacity: fadeOut }}>
        <GridBackdrop bgHex={card.background_hex} />
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: "0 84px",
            gap: 28,
          }}
        >
          {card.title ? (
            <div
              style={{
                color: card.title_color_hex || "#111827",
                fontFamily: "Montserrat, system-ui, sans-serif",
                fontSize: 56,
                fontWeight: 800,
                textAlign: "center",
                marginBottom: 14,
                transform: `translateY(${slideY}px)`,
                opacity: enterSpring,
              }}
            >
              {card.title}
            </div>
          ) : null}

          {items.map((raw, idx) => {
            const itemSpring = spring({
              frame: Math.max(0, frame - idx * 8),
              fps,
              config: { damping: 14, stiffness: 200 },
            });
            const isPositive = idx === items.length - 1 || raw.toLowerCase().startsWith("new");
            return (
              <div
                key={idx}
                style={{
                  width: "100%",
                  backgroundColor: "#FFFFFF",
                  borderRadius: 28,
                  padding: "36px 40px",
                  boxShadow: "0 18px 42px rgba(17, 24, 39, 0.10)",
                  borderLeft: `12px solid ${isPositive ? "#16A34A" : "#DC2626"}`,
                  display: "flex",
                  alignItems: "center",
                  gap: 26,
                  transform: `translateY(${interpolate(itemSpring, [0, 1], [44, 0])}px) scale(${interpolate(itemSpring, [0, 1], [0.94, 1])})`,
                  opacity: itemSpring,
                }}
              >
                <div
                  style={{
                    width: 60,
                    height: 60,
                    borderRadius: 30,
                    backgroundColor: isPositive ? "#DCFCE7" : "#FEE2E2",
                    color: isPositive ? "#15803D" : "#B91C1C",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontSize: 34,
                    fontWeight: 900,
                    flexShrink: 0,
                  }}
                >
                  {isPositive ? "✓" : "✕"}
                </div>
                <div
                  style={{
                    color: "#111827",
                    fontFamily: "Montserrat, system-ui, sans-serif",
                    fontSize: 40,
                    fontWeight: 700,
                    lineHeight: 1.25,
                  }}
                >
                  {raw}
                </div>
              </div>
            );
          })}
        </AbsoluteFill>
      </AbsoluteFill>
    );
  }

  // 4. Animated iOS-style Notification Card
  if (card.card_type === "notification_card") {
    const items = (card.items && card.items.length > 0 ? card.items : ["Coffee Shop | Free 3rd latte waiting for you!"]).slice(0, 3);
    return (
      <AbsoluteFill style={{ opacity: fadeOut }}>
        <GridBackdrop bgHex={card.background_hex} />
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: "0 76px",
            gap: 24,
          }}
        >
          {card.title ? (
            <div
              style={{
                color: card.title_color_hex || "#111827",
                fontFamily: "Montserrat, system-ui, sans-serif",
                fontSize: 52,
                fontWeight: 800,
                textAlign: "center",
                marginBottom: 16,
                opacity: enterSpring,
              }}
            >
              {card.title}
            </div>
          ) : null}

          {items.map((raw, idx) => {
            const parts = raw.split("|").map((s) => s.trim());
            const sender = parts.length > 1 ? parts[0] : "VIP Insider";
            const msg = parts.length > 1 ? parts.slice(1).join(" | ") : raw;
            const popSpring = spring({
              frame: Math.max(0, frame - idx * 9),
              fps,
              config: { damping: 12, stiffness: 240, mass: 0.6 },
            });
            return (
              <div
                key={idx}
                style={{
                  width: "100%",
                  backgroundColor: "rgba(255, 255, 255, 0.96)",
                  borderRadius: 30,
                  padding: "30px 34px",
                  boxShadow: "0 20px 48px rgba(17, 24, 39, 0.13)",
                  border: "1px solid rgba(17, 24, 39, 0.07)",
                  display: "flex",
                  alignItems: "center",
                  gap: 24,
                  transform: `translateY(${interpolate(popSpring, [0, 1], [-40, 0])}px) scale(${interpolate(popSpring, [0, 1], [0.88, 1])})`,
                  opacity: popSpring,
                }}
              >
                <div
                  style={{
                    width: 72,
                    height: 72,
                    borderRadius: 18,
                    backgroundColor: "#111827",
                    color: "#FFFFFF",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontSize: 34,
                    fontWeight: 800,
                    flexShrink: 0,
                  }}
                >
                  ★
                </div>
                <div style={{ flex: 1 }}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      marginBottom: 6,
                      fontFamily: "Montserrat, system-ui, sans-serif",
                    }}
                  >
                    <span style={{ fontSize: 30, fontWeight: 800, color: "#111827" }}>{sender}</span>
                    <span style={{ fontSize: 24, fontWeight: 600, color: "#6B7280" }}>now</span>
                  </div>
                  <div
                    style={{
                      fontFamily: "Montserrat, system-ui, sans-serif",
                      fontSize: 32,
                      fontWeight: 500,
                      color: "#374151",
                      lineHeight: 1.28,
                    }}
                  >
                    {msg}
                  </div>
                </div>
              </div>
            );
          })}
        </AbsoluteFill>
      </AbsoluteFill>
    );
  }

  // 5. Animated Checklist Card
  if (card.card_type === "checklist_card") {
    const items = (card.items && card.items.length > 0 ? card.items : ["Spot your regulars", "Remember their name", "Surprise them cleanly"]).slice(0, 4);
    return (
      <AbsoluteFill style={{ opacity: fadeOut }}>
        <GridBackdrop bgHex={card.background_hex} />
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: "0 82px",
          }}
        >
          <div
            style={{
              width: "100%",
              backgroundColor: "#FFFFFF",
              borderRadius: 36,
              padding: "48px 44px",
              boxShadow: "0 24px 56px rgba(17, 24, 39, 0.12)",
              transform: `translateY(${slideY}px)`,
              opacity: enterSpring,
            }}
          >
            {card.title ? (
              <div
                style={{
                  color: card.title_color_hex || "#111827",
                  fontFamily: "Montserrat, system-ui, sans-serif",
                  fontSize: 48,
                  fontWeight: 800,
                  marginBottom: 32,
                  textAlign: "center",
                }}
              >
                {card.title}
              </div>
            ) : null}

            <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
              {items.map((item, idx) => {
                const rowSpring = spring({
                  frame: Math.max(0, frame - idx * 7),
                  fps,
                  config: { damping: 14, stiffness: 220 },
                });
                return (
                  <div
                    key={idx}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 22,
                      padding: "18px 22px",
                      borderRadius: 20,
                      backgroundColor: "#F9FAFB",
                      transform: `translateX(${interpolate(rowSpring, [0, 1], [-28, 0])}px)`,
                      opacity: rowSpring,
                    }}
                  >
                    <div
                      style={{
                        width: 52,
                        height: 52,
                        borderRadius: 26,
                        backgroundColor: "#16A34A",
                        color: "#FFFFFF",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontSize: 30,
                        fontWeight: 900,
                        flexShrink: 0,
                        transform: `scale(${rowSpring})`,
                      }}
                    >
                      ✓
                    </div>
                    <div
                      style={{
                        fontFamily: "Montserrat, system-ui, sans-serif",
                        fontSize: 36,
                        fontWeight: 700,
                        color: "#111827",
                        lineHeight: 1.22,
                      }}
                    >
                      {item}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </AbsoluteFill>
      </AbsoluteFill>
    );
  }

  // 6. Signature Intro Badge Card ("This is" + tilted cream script ribbon overlapping photo/video)
  if (card.card_type === "intro_badge_card") {
    const mediaScale = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.05], {
      extrapolateRight: "clamp",
    });
    const ribbonSpring = spring({
      frame: Math.max(0, frame - 4),
      fps,
      config: { damping: 12, stiffness: 210, mass: 0.6 },
    });
    return (
      <AbsoluteFill style={{ backgroundColor: card.background_hex || "#9AD0F5", opacity: fadeOut }}>
        {card.asset_filename ? (
          <div
            style={{
              position: "absolute",
              top: "23%",
              left: "18%",
              width: "64%",
              height: "56%",
              overflow: "hidden",
              borderRadius: 10,
              boxShadow: "0 20px 50px rgba(17, 24, 39, 0.20)",
              transform: `translateY(${slideY}px)`,
              opacity: enterSpring,
            }}
          >
            <MediaFill filename={card.asset_filename} mediaBaseUrl={mediaBaseUrl} scale={mediaScale} />
          </div>
        ) : null}

        {/* Top-left bold white outlined setup word ("This is") */}
        <div
          style={{
            position: "absolute",
            top: "17.5%",
            left: "13%",
            color: "#FFFFFF",
            fontFamily: "Montserrat, 'Helvetica Neue', Arial, sans-serif",
            fontSize: 68,
            fontWeight: 900,
            letterSpacing: -1,
            textShadow: WHITE_OUTLINE_SHADOW,
            transform: `translateY(${slideY}px)`,
            opacity: enterSpring,
          }}
        >
          {card.badge_text || "This is"}
        </div>

        {/* Top-right tilted warm cream ribbon with burgundy script title */}
        {card.title ? (
          <div
            style={{
              position: "absolute",
              top: "18.5%",
              right: "10%",
              backgroundColor: "#F5EFE1",
              padding: "10px 34px 14px 34px",
              borderRadius: 12,
              boxShadow: "0 12px 28px rgba(17, 24, 39, 0.22)",
              transform: `rotate(-7deg) scale(${interpolate(ribbonSpring, [0, 1], [0.75, 1])})`,
              opacity: ribbonSpring,
              maxWidth: "56%",
            }}
          >
            <div
              style={{
                color: "#7A121C",
                fontFamily: "'Snell Roundhand', 'Brush Script MT', 'Romanesco', cursive",
                fontSize: Math.min(70, card.title_size_px || 66),
                fontWeight: 700,
                lineHeight: 1.05,
                whiteSpace: "nowrap",
              }}
            >
              {card.title}
            </div>
          </div>
        ) : null}

        {card.show_star_doodle ? (
          <svg
            width="64"
            height="64"
            viewBox="0 0 100 100"
            style={{
              position: "absolute",
              left: "11%",
              bottom: "20%",
              transform: `rotate(-14deg) scale(${ribbonSpring})`,
            }}
          >
            <path
              d="M50 4 L60 40 L96 50 L60 60 L50 96 L40 60 L4 50 L40 40 Z"
              fill="#7A121C"
            />
          </svg>
        ) : null}
      </AbsoluteFill>
    );
  }

  // 7. Signature 2x2 Collage Grid Card on solid pastel backdrop
  if (card.card_type === "collage_grid_card") {
    const tiles = (card.collage_filenames && card.collage_filenames.length > 0
      ? card.collage_filenames
      : card.asset_filename
        ? [card.asset_filename]
        : []
    ).slice(0, 4);
    const isWhiteTitle = (card.title_color_hex || "#FFFFFF").toUpperCase() === "#FFFFFF";
    return (
      <AbsoluteFill style={{ backgroundColor: card.background_hex || "#9AD0F5", opacity: fadeOut }}>
        {card.title ? (
          <div
            style={{
              position: "absolute",
              top: "14.5%",
              left: "8%",
              right: "8%",
              textAlign: "center",
              color: card.title_color_hex || "#FFFFFF",
              fontFamily: "Montserrat, 'Helvetica Neue', Arial, sans-serif",
              fontSize: Math.min(68, (card.title_size_px || 58) + 6),
              fontWeight: 900,
              letterSpacing: -0.8,
              lineHeight: 1.12,
              textShadow: isWhiteTitle ? WHITE_OUTLINE_SHADOW : undefined,
              transform: `translateY(${slideY}px)`,
              opacity: enterSpring,
            }}
          >
            {card.title}
          </div>
        ) : null}

        <div
          style={{
            position: "absolute",
            top: "24%",
            left: "11%",
            width: "78%",
            height: "54%",
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gridTemplateRows: "1fr 1fr",
            gap: 14,
          }}
        >
          {tiles.map((filename, idx) => {
            const tileSpring = spring({
              frame: Math.max(0, frame - idx * 3),
              fps,
              config: { damping: 14, stiffness: 210, mass: 0.6 },
            });
            return (
              <div
                key={`${filename}-${idx}`}
                style={{
                  overflow: "hidden",
                  borderRadius: 10,
                  boxShadow: "0 12px 26px rgba(17, 24, 39, 0.16)",
                  transform: `scale(${interpolate(tileSpring, [0, 1], [0.88, 1])})`,
                  opacity: tileSpring,
                }}
              >
                <MediaFill filename={filename} mediaBaseUrl={mediaBaseUrl} scale={1.02} />
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    );
  }

  // 8. Default clean pastel framed photo_card (supports both photos and muted MP4 B-roll)
  const photoScale = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.05], {
    extrapolateRight: "clamp",
  });
  const isWhiteTitle = (card.title_color_hex || "#FFFFFF").toUpperCase() === "#FFFFFF";

  return (
    <AbsoluteFill style={{ backgroundColor: card.background_hex || "#9AD0F5", opacity: fadeOut }}>
      {card.title ? (
        <div
          style={{
            position: "absolute",
            top: `${Math.min(80, Math.max(8, card.title_y * 100))}%`,
            left: "9%",
            right: "9%",
            transform: `translateY(calc(-50% + ${slideY}px))`,
            opacity: enterSpring,
            textAlign: "center",
            color: card.title_color_hex || "#FFFFFF",
            fontFamily: `${card.title_font_family || "Montserrat"}, 'Helvetica Neue', Arial, sans-serif`,
            fontSize: (card.title_size_px || 62) + 6,
            fontWeight: 900,
            letterSpacing: -0.8,
            lineHeight: 1.12,
            textShadow: isWhiteTitle ? WHITE_OUTLINE_SHADOW : undefined,
          }}
        >
          {card.title}
        </div>
      ) : null}

      {card.show_star_doodle ? (
        <svg
          width="64"
          height="64"
          viewBox="0 0 100 100"
          style={{
            position: "absolute",
            right: "11%",
            top: `${Math.max(5, card.title_y * 100 - 6)}%`,
            transform: `rotate(-12deg) scale(${enterSpring})`,
          }}
        >
          <path
            d="M50 4 L60 40 L96 50 L60 60 L50 96 L40 60 L4 50 L40 40 Z"
            fill="#7A121C"
          />
        </svg>
      ) : null}

      {card.asset_filename ? (
        <div
          style={{
            position: "absolute",
            top: "25%",
            left: "17%",
            right: "17%",
            bottom: "19%",
            display: "flex",
            justifyContent: "center",
            alignItems: "center",
            overflow: "hidden",
            borderRadius: 12,
            boxShadow: "0 22px 48px rgba(17, 24, 39, 0.20)",
            transform: `translateY(${slideY}px)`,
            opacity: enterSpring,
          }}
        >
          <MediaFill filename={card.asset_filename} mediaBaseUrl={mediaBaseUrl} scale={photoScale} />
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
