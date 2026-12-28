import { useEffect, useState } from "react";

export type GameIconSize = "xs" | "sm" | "md" | "lg";
export type GameIconFrame =
  | "glass"
  | "unique"
  | "rare"
  | "gem-str"
  | "gem-dex"
  | "gem-int"
  | "gem-white"
  | "none";

interface GameIconProps {
  src?: string | null;
  alt: string;
  size?: GameIconSize;
  frame?: GameIconFrame;
  title?: string;
}

export function gemColorToFrame(color?: number): GameIconFrame {
  if (color === 1) return "gem-str";
  if (color === 2) return "gem-dex";
  if (color === 3) return "gem-int";
  return "gem-white";
}

function initials(text: string): string {
  const parts = (text || "?").trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return (parts[0] || "?").slice(0, 2).toUpperCase();
}

export function GameIcon({
  src,
  alt,
  size = "md",
  frame = "glass",
  title,
}: GameIconProps) {
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
  }, [src]);
  const showImage = Boolean(src && src.trim() && !failed);
  const label = title || alt;

  if (frame === "none") {
    if (!showImage) return null;
    return (
      <img
        src={src!}
        alt={alt}
        title={label}
        className={`inline-orb-icon inline-orb-${size}`}
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
      />
    );
  }

  return (
    <span
      className={`game-icon-frame game-icon-${size} frame-${frame}`}
      title={label}
    >
      {showImage ? (
        <img
          src={src!}
          alt={alt}
          className="game-icon-img"
          referrerPolicy="no-referrer"
          onError={() => setFailed(true)}
        />
      ) : (
        <span className="game-icon-fallback">{initials(alt)}</span>
      )}
    </span>
  );
}
