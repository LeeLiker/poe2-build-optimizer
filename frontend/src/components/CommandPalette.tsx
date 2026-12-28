import { useRef, useEffect, useState, useCallback, useMemo } from "react";
import { Command, Compass, Search, Sparkles, Zap } from "lucide-react";
import type { TreeVisualNode } from "../types/optimizer";
import { fetchPlannerSkills } from "../api/plannerClient";

export interface PaletteAction {
  id: string;
  label: string;
  hint?: string;
  group: "Actions";
  onRun: () => void;
}

export interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  actions: PaletteAction[];
  treeNodes: TreeVisualNode[];
  onJumpToNode: (nodeId: number) => void;
  onPickSkill: (skillName: string) => void;
}

interface CombinedItem {
  id: string;
  label: string;
  hint?: string;
  group: string;
  icon: React.ReactNode;
  onSelect: () => void;
}

export function CommandPalette({
  open,
  onClose,
  actions,
  treeNodes,
  onJumpToNode,
  onPickSkill,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const [skillResults, setSkillResults] = useState<
    Array<{ name: string; icon?: string; gem_type?: string }>
  >([]);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Reset state when opened
  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIdx(0);
      setSkillResults([]);
      // Auto-focus after render
      requestAnimationFrame(() => {
        inputRef.current?.focus();
      });
    }
  }, [open]);

  // Global keyboard listener for Ctrl+K / Cmd+K toggle
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        if (open) {
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, onClose]);

  // Debounced skill search
  useEffect(() => {
    if (debounceRef.current) {
      clearTimeout(debounceRef.current);
      debounceRef.current = null;
    }
    if (query.trim().length >= 2) {
      debounceRef.current = setTimeout(() => {
        fetchPlannerSkills(query, "active", 6)
          .then((res) => {
            setSkillResults(
              (res.items || []).map((it) => ({
                name: it.name,
                icon: it.icon ?? undefined,
                gem_type: it.gem_type,
              }))
            );
          })
          .catch(() => {
            setSkillResults([]);
          });
      }, 160);
    } else {
      setSkillResults([]);
    }
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [query]);

  // Scroll active item into view
  useEffect(() => {
    if (listRef.current) {
      const activeEl = listRef.current.querySelector(".palette-item.active");
      if (activeEl) {
        activeEl.scrollIntoView({ block: "nearest" });
      }
    }
  }, [activeIdx]);

  const items = useMemo<CombinedItem[]>(() => {
    const result: CombinedItem[] = [];
    const q = query.toLowerCase();

    // Quick Actions
    const filteredActions = actions.filter((a) => {
      if (!q) return true;
      return (
        a.label.toLowerCase().includes(q) ||
        (a.hint && a.hint.toLowerCase().includes(q))
      );
    });
    for (const a of filteredActions) {
      result.push({
        id: `action-${a.id}`,
        label: a.label,
        hint: a.hint,
        group: "Actions",
        icon: <Zap size={14} />,
        onSelect: () => {
          a.onRun();
          onClose();
        },
      });
    }

    // Tree Nodes: keystones & notables
    const relevantNodes = treeNodes.filter(
      (n) => n.kind === "keystone" || n.kind === "notable"
    );
    let filteredNodes: TreeVisualNode[];
    if (!q) {
      filteredNodes = relevantNodes.filter((n) => n.kind === "keystone").slice(0, 4);
    } else {
      filteredNodes = relevantNodes
        .filter((n) => n.name.toLowerCase().includes(q))
        .slice(0, 8);
    }
    for (const n of filteredNodes) {
      result.push({
        id: `node-${n.id}`,
        label: n.name,
        hint: n.kind,
        group: "Passive Tree",
        icon: <Compass size={14} />,
        onSelect: () => {
          onJumpToNode(n.id);
          onClose();
        },
      });
    }

    // PoE 2 Active Skills
    if (query.trim().length >= 2) {
      for (const sk of skillResults) {
        result.push({
          id: `skill-${sk.name}`,
          label: sk.name,
          hint: sk.gem_type,
          group: "Skills",
          icon: (
            <GameIcon src={sk.icon ?? undefined} alt={sk.name} size="xs" />
          ),
          onSelect: () => {
            onPickSkill(sk.name);
            onClose();
          },
        });
      }
    }

    return result;
  }, [query, actions, treeNodes, skillResults, onClose, onJumpToNode, onPickSkill]);

  // Reset activeIdx when items change
  useEffect(() => {
    setActiveIdx(0);
  }, [items.length]);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIdx((prev) => (prev + 1) % items.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIdx((prev) => (prev - 1 + items.length) % items.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (items[activeIdx]) {
          items[activeIdx].onSelect();
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    },
    [items, activeIdx, onClose]
  );

  if (!open) return null;

  // Group items for rendering
  const groupedItems: Array<{ group: string; items: Array<{ item: CombinedItem; idx: number }> }> = [];
  let currentGroup = "";
  items.forEach((item, idx) => {
    if (item.group !== currentGroup) {
      currentGroup = item.group;
      groupedItems.push({ group: currentGroup, items: [] });
    }
    groupedItems[groupedItems.length - 1].items.push({ item, idx });
  });

  return (
    <div
      className="palette-overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="palette-modal" onKeyDown={handleKeyDown}>
        <div className="palette-input-row">
          <Search size={16} className="palette-input-icon" />
          <input
            ref={inputRef}
            className="palette-input"
            type="text"
            placeholder="Search actions, nodes, skills…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <Command size={14} className="palette-input-badge" />
        </div>
        <div className="palette-list" ref={listRef}>
          {groupedItems.map(({ group, items: groupItems }) => (
            <div key={group}>
              <div className="palette-group-label">
                {group === "Actions" && <Zap size={12} />}
                {group === "Passive Tree" && <Compass size={12} />}
                {group === "Skills" && <Sparkles size={12} />}
                <span>{group}</span>
              </div>
              {groupItems.map(({ item, idx }) => (
                <div
                  key={item.id}
                  className={`palette-item${idx === activeIdx ? " active" : ""}`}
                  onMouseEnter={() => setActiveIdx(idx)}
                  onClick={() => item.onSelect()}
                >
                  <span className="palette-item-icon">{item.icon}</span>
                  <span className="palette-item-label">{item.label}</span>
                  {item.hint && (
                    <span className="palette-item-meta">{item.hint}</span>
                  )}
                </div>
              ))}
            </div>
          ))}
          {items.length === 0 && (
            <div className="palette-empty">No results found</div>
          )}
        </div>
        <div className="palette-footer">
          <span>↑↓ Navigate</span>
          <span>·</span>
          <span>↵ Select</span>
          <span>·</span>
          <span>Esc Close</span>
          <span>·</span>
          <span>Ctrl+K Toggle</span>
        </div>
      </div>
    </div>
  );
}

/** Minimal inline game icon component for skill gems */
function GameIcon({
  src,
  alt,
  size,
}: {
  src?: string;
  alt: string;
  size: "xs" | "sm" | "md";
}) {
  const dim = size === "xs" ? 16 : size === "sm" ? 24 : 32;
  if (!src) {
    return (
      <span
        className="game-icon-placeholder"
        style={{ width: dim, height: dim }}
        aria-label={alt}
      />
    );
  }
  return (
    <img
      src={src}
      alt={alt}
      width={dim}
      height={dim}
      className="game-icon"
    />
  );
}
