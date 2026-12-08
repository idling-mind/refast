/**
 * KeyboardShortcut component
 *
 * An invisible component that captures keyboard shortcuts and fires server
 * callbacks.  Multiple instances may coexist on the same page; a global
 * registry handles priority-based dispatch and optional event bubbling.
 */

import { useEffect, useId, useRef } from 'react';
import { useEventManager } from '../../events/EventManager';
import { CallbackProp } from './types';
import { isCallbackRef } from '../../utils/actionExecutor';

// ---------------------------------------------------------------------------
// Global shortcut registry
// ---------------------------------------------------------------------------

interface ShortcutEntry {
  componentId: string;
  priority: number;
  bubble: boolean;
  preventDefault: boolean;
  allowInInputs: boolean;
  handler: () => void;
}

/** normalised combo string → sorted (descending priority) list of entries */
const registry = new Map<string, ShortcutEntry[]>();

/** Insert or update a single entry in the registry, keeping entries sorted. */
function registerEntry(combo: string, entry: ShortcutEntry): void {
  if (!combo) return;
  if (!registry.has(combo)) {
    registry.set(combo, []);
  }
  const list = registry.get(combo)!;
  // Remove any previous entry for the same component + combo
  const idx = list.findIndex((e) => e.componentId === entry.componentId);
  if (idx !== -1) list.splice(idx, 1);
  list.push(entry);
  // Sort descending so index 0 is highest priority
  list.sort((a, b) => b.priority - a.priority);
  ensureListener();
}

function unregisterComponent(componentId: string): void {
  for (const [combo, list] of registry.entries()) {
    const filtered = list.filter((e) => e.componentId !== componentId);
    if (filtered.length === 0) {
      registry.delete(combo);
    } else {
      registry.set(combo, filtered);
    }
  }
  detachListenerIfEmpty();
}

// ---------------------------------------------------------------------------
// Key combo normalisation
// ---------------------------------------------------------------------------

/** Normalise a key combo string to a canonical form. */
export function normaliseCombo(raw: string): string {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim().toLowerCase();
  if (!trimmed) return '';
  if (trimmed === '+') return '+';

  // If the combo ends with a trailing literal '+' key (e.g. "ctrl++" or "ctrl+shift++"),
  // preserve that final '+' before splitting on '+'.
  const hasTrailingPlusKey = /\+\s*\+$/.test(trimmed);
  const working = hasTrailingPlusKey ? trimmed.replace(/\+\s*\+$/, '') : trimmed;

  const parts = working
    .split('+')
    .map((p) => p.trim())
    .filter(Boolean);

  const modifiers = new Set<string>();
  const keys: string[] = [];

  for (const part of parts) {
    if (part === 'ctrl' || part === 'control') {
      modifiers.add('ctrl');
    } else if (part === 'shift') {
      modifiers.add('shift');
    } else if (part === 'alt') {
      modifiers.add('alt');
    } else if (part === 'meta' || part === 'cmd' || part === 'command' || part === 'win') {
      modifiers.add('meta');
    } else if (part === 'plus') {
      keys.push('+');
    } else {
      keys.push(part);
    }
  }

  if (hasTrailingPlusKey) {
    keys.push('+');
  }

  const modOrder = ['ctrl', 'shift', 'alt', 'meta'].filter((m) => modifiers.has(m));
  return [...modOrder, ...keys].join('+');
}

/** Build a normalised combo string from a keyboard event. */
function comboFromEvent(e: KeyboardEvent): string {
  if (!e.key) return '';
  const modifiers: string[] = [];
  if (e.ctrlKey) modifiers.push('ctrl');
  if (e.shiftKey) modifiers.push('shift');
  if (e.altKey) modifiers.push('alt');
  if (e.metaKey) modifiers.push('meta');

  // Normalise the key: use e.key, lowercased, with space mapped to 'space'
  const key = e.key === ' ' ? 'space' : e.key.toLowerCase();
  return [...modifiers, key].join('+');
}

// ---------------------------------------------------------------------------
// Document-level listener (single, shared, ref-counted via registry.size)
// ---------------------------------------------------------------------------

let listenerActive = false;

function handleGlobalKeyDown(e: KeyboardEvent): void {
  // Guard against browser autofill / synthetic events with missing e.key
  if (!e.key) return;

  const target = e.target as HTMLElement | null;
  const isEditable =
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement ||
    Boolean(target?.isContentEditable);

  const combo = comboFromEvent(e);
  if (!combo) return;

  const entries = registry.get(combo);
  if (!entries || entries.length === 0) return;

  let defaultPrevented = false;

  for (const entry of entries) {
    // Do not hijack shortcuts (including Ctrl+C/V/Z/A) inside editable controls
    // unless the shortcut explicitly opts in via allowInInputs.
    if (isEditable && !entry.allowInInputs) continue;

    if (entry.preventDefault && !defaultPrevented) {
      e.preventDefault();
      defaultPrevented = true;
    }

    entry.handler();

    if (!entry.bubble) break; // stop propagating after this handler
  }
}

function ensureListener(): void {
  if (listenerActive || typeof document === 'undefined') return;
  listenerActive = true;
  document.addEventListener(
    'keydown',
    handleGlobalKeyDown,
    true, // capture phase so we run before any React synthetic events
  );
}

function detachListenerIfEmpty(): void {
  if (!listenerActive || registry.size > 0 || typeof document === 'undefined') return;
  document.removeEventListener('keydown', handleGlobalKeyDown, true);
  listenerActive = false;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export interface ShortcutDefinition {
  [combo: string]: CallbackProp | null | undefined;
}

export interface KeyboardShortcutProps {
  id?: string;
  shortcuts?: ShortcutDefinition | null;
  priority?: number;
  bubble?: boolean;
  preventDefault?: boolean;
  enabled?: boolean;
  /** Allow shortcuts to trigger while focus is inside input/textarea/select/contentEditable. Defaults to false. */
  allowInInputs?: boolean;
}

/**
 * Invisible component that registers keyboard shortcuts and fires server
 * callbacks.  Renders nothing to the DOM.
 */
export function KeyboardShortcut({
  id,
  shortcuts,
  priority = 0,
  bubble = false,
  preventDefault = true,
  enabled = true,
  allowInInputs = false,
}: KeyboardShortcutProps): null {
  const eventManager = useEventManager();
  const generatedId = useId();
  const componentId = id ?? generatedId;

  const safeShortcuts: ShortcutDefinition =
    shortcuts && typeof shortcuts === 'object' ? shortcuts : {};

  let shortcutsKey = '';
  try {
    shortcutsKey = JSON.stringify(safeShortcuts);
  } catch {
    shortcutsKey = '';
  }

  // Stable ref so the keydown handler always uses the latest props
  const propsRef = useRef({ shortcuts: safeShortcuts, priority, bubble, preventDefault, enabled, allowInInputs, id: componentId });
  propsRef.current = { shortcuts: safeShortcuts, priority, bubble, preventDefault, enabled, allowInInputs, id: componentId };

  useEffect(() => {
    if (!enabled) {
      unregisterComponent(componentId);
      return;
    }

    // Register all combos for this component
    for (const [rawCombo, cbRef] of Object.entries(safeShortcuts)) {
      if (!cbRef || !isCallbackRef(cbRef)) continue;

      const combo = normaliseCombo(rawCombo);
      if (!combo) continue;
      const callbackId = cbRef.callbackId;
      const boundArgs = cbRef.boundArgs ?? {};

      registerEntry(combo, {
        componentId,
        priority,
        bubble,
        preventDefault,
        allowInInputs,
        handler: () => {
          eventManager.invokeCallback(callbackId, boundArgs, {
            shortcut: rawCombo,
            combo,
          });
        },
      });
    }

    return () => {
      unregisterComponent(componentId);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [componentId, enabled, priority, bubble, preventDefault, allowInInputs, shortcutsKey]);

  return null;
}
