import React from "react";
import { GameIcon } from "./GameIcon";

export interface RuneSocketDetail {
  name: string;
  icon?: string | null;
}

export interface RuneSocketBarProps {
  socketCount?: number;
  runeDetails?: RuneSocketDetail[];
  compact?: boolean;
  showLabels?: boolean;
}

export const RuneSocketBar: React.FC<RuneSocketBarProps> = ({
  socketCount,
  runeDetails,
  compact = false,
  showLabels = false,
}) => {
  const filled = runeDetails ?? [];
  const total = Math.max(socketCount ?? 0, filled.length);

  if (total <= 0) {
    return null;
  }

  const sockets: React.ReactNode[] = [];

  for (let i = 0; i < total; i++) {
    if (i < filled.length) {
      const detail = filled[i];
      sockets.push(
        <div
          key={i}
          className="rune-socket-pip filled"
          title={`Socket ${i + 1}: ${detail.name}`}
        >
          {detail.icon ? (
            <GameIcon
              src={detail.icon ?? undefined}
              alt={detail.name}
              size="xs"
              frame="none"
            />
          ) : (
            <span className="rune-socket-fallback">◆</span>
          )}
          {showLabels && (
            <span className="rune-socket-name">{detail.name}</span>
          )}
        </div>
      );
    } else {
      sockets.push(
        <div
          key={i}
          className="rune-socket-pip empty"
          title={`Socket ${i + 1}: Empty Rune Socket`}
        >
          <span className="rune-socket-empty-ring" />
        </div>
      );
    }
  }

  return (
    <div
      className={`rune-socket-bar${compact ? " compact" : ""}${showLabels ? " with-labels" : ""}`}
      aria-label={`${filled.length} of ${total} rune sockets filled`}
    >
      {sockets}
    </div>
  );
};
