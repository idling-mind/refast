import { useState, useCallback, useRef, useEffect } from 'react';
import { ComponentTree, ComponentUpdate, UpdateMessage, StateManagerState } from '../types';
import { propStore } from './PropStore';
import { refastBus } from '../utils/eventBus';

const FORBIDDEN_KEYS: ReadonlySet<string> = new Set([
  '__proto__',
  'constructor',
  'prototype',
]);

function hasOwn(obj: object, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

/**
 * Shallow-copy a plain record while stripping prototype-pollution keys.
 */
function sanitizeRecord(obj: Record<string, unknown>): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  for (const key of Object.keys(obj)) {
    if (!FORBIDDEN_KEYS.has(key)) {
      result[key] = obj[key];
    }
  }
  return result;
}

/**
 * Validate a navigation URL against XSS schemes (`javascript:`, `vbscript:`, `data:`)
 * and enforce same-origin checks when `allowExternal` is false (e.g. `history.pushState`).
 */
export function sanitizeNavigationUrl(
  rawUrl: string | undefined,
  allowExternal: boolean
): string | null {
  if (typeof rawUrl !== 'string') return null;

  // Strip ASCII control characters (including tabs/newlines used to bypass scheme checks)
  // eslint-disable-next-line no-control-regex
  const trimmed = rawUrl.replace(/[\u0000-\u001F\u007F]/g, '').trim();
  if (!trimmed) return null;

  // Reject protocol-relative URLs when external destinations are disallowed
  if (!allowExternal && trimmed.startsWith('//')) {
    return null;
  }

  try {
    const base =
      typeof window !== 'undefined' && window.location?.origin
        ? window.location.origin
        : 'http://localhost';
    const parsed = new URL(trimmed, base);

    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return null;
    }

    if (!allowExternal && typeof window !== 'undefined' && window.location?.origin) {
      if (parsed.origin !== window.location.origin) {
        return null;
      }
    }

    return trimmed;
  } catch {
    return null;
  }
}

/**
 * Cycle-safe, key-order-independent structural equality check.
 */
export function deepEqual(
  a: unknown,
  b: unknown,
  seen: WeakMap<object, WeakSet<object>> = new WeakMap()
): boolean {
  if (Object.is(a, b)) return true;
  if (a === null || b === null || typeof a !== 'object' || typeof b !== 'object') {
    return false;
  }

  if (a instanceof Date || b instanceof Date) {
    return a instanceof Date && b instanceof Date && Object.is(a.getTime(), b.getTime());
  }

  if (a instanceof RegExp || b instanceof RegExp) {
    return a instanceof RegExp && b instanceof RegExp && a.source === b.source && a.flags === b.flags;
  }

  const isArrA = Array.isArray(a);
  const isArrB = Array.isArray(b);
  if (isArrA !== isArrB) return false;

  // Cycle protection: if we are already comparing this exact pair, assume equal
  const seenForA = seen.get(a);
  if (seenForA?.has(b)) {
    return true;
  }
  if (seenForA) {
    seenForA.add(b);
  } else {
    seen.set(a, new WeakSet([b]));
  }

  if (isArrA && isArrB) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) {
      if (!deepEqual(a[i], b[i], seen)) return false;
    }
    return true;
  }

  const objA = a as Record<string, unknown>;
  const objB = b as Record<string, unknown>;
  const keysA = Object.keys(objA);
  const keysB = Object.keys(objB);

  if (keysA.length !== keysB.length) return false;

  for (const key of keysA) {
    if (!hasOwn(objB, key)) return false;
    if (!deepEqual(objA[key], objB[key], seen)) return false;
  }

  return true;
}

/**
 * Deep equality check for component props.
 */
export function propsEqual(
  props1: Record<string, unknown> | undefined,
  props2: Record<string, unknown> | undefined
): boolean {
  if (props1 === props2) return true;
  if (!props1 || !props2) return false;
  return deepEqual(props1, props2);
}

/**
 * Diff two component trees and apply minimal updates.
 * Returns the new tree with only changed parts replaced.
 *
 * IMPORTANT: Never overwrites differing explicit server IDs (`oldTree.id !== newTree.id`).
 * Only nodes with matching `type` AND matching `id` are reconciled in place.
 */
export function diffAndMerge(
  oldTree: ComponentTree,
  newTree: ComponentTree
): { tree: ComponentTree; changed: boolean } {
  // If types or IDs don't match, replace entirely — never clobber explicit server IDs.
  if (oldTree.type !== newTree.type || oldTree.id !== newTree.id) {
    return { tree: newTree, changed: true };
  }

  // Check if props changed
  const propsChanged = !propsEqual(oldTree.props, newTree.props);

  // Recursively diff children (matching by id when available so reordered siblings
  // keep unchanged references without overwriting server IDs)
  const oldChildren = oldTree.children || [];
  const newChildrenArr = newTree.children || [];
  let childrenChanged = oldChildren.length !== newChildrenArr.length;
  const newChildren: (ComponentTree | string)[] = [];

  const oldComponentById = new Map<string, { child: ComponentTree; index: number }>();
  for (let i = 0; i < oldChildren.length; i++) {
    const c = oldChildren[i];
    if (typeof c !== 'string' && c.id) {
      oldComponentById.set(c.id, { child: c, index: i });
    }
  }

  for (let i = 0; i < newChildrenArr.length; i++) {
    const oldChild = oldChildren[i];
    const newChild = newChildrenArr[i];

    if (typeof newChild === 'string') {
      if (oldChild !== newChild) {
        childrenChanged = true;
      }
      newChildren.push(newChild);
      continue;
    }

    // Match against the same-index old child if IDs match, otherwise look up by ID
    if (oldChild && typeof oldChild !== 'string' && oldChild.id === newChild.id) {
      const result = diffAndMerge(oldChild, newChild);
      if (result.changed) {
        childrenChanged = true;
      }
      newChildren.push(result.tree);
    } else {
      const matched = newChild.id ? oldComponentById.get(newChild.id) : undefined;
      if (matched) {
        // Position shifted (or replaced a string) — order changed, but preserve unchanged subtree refs
        childrenChanged = true;
        const result = diffAndMerge(matched.child, newChild);
        newChildren.push(result.tree);
      } else {
        childrenChanged = true;
        newChildren.push(newChild);
      }
    }
  }

  // If nothing changed, return the old tree (preserves reference)
  if (!propsChanged && !childrenChanged) {
    return { tree: oldTree, changed: false };
  }

  // Return merged tree
  return {
    tree: {
      ...newTree,
      // Keep old props reference if unchanged
      props: propsChanged ? newTree.props : oldTree.props,
      children: newChildren,
    },
    changed: true,
  };
}

/**
 * A single queued update operation targeting a component ID.
 */
export interface PendingUpdate {
  update: ComponentTree | null;
  operation: string;
}

/**
 * Normalize an incoming update payload (from either `UpdateMessage` or `ComponentUpdate`)
 * into the internal `ComponentTree | null` representation expected by `applyUpdate`/`applyUpdates`.
 */
export function buildUpdatePayload(
  source: Pick<
    ComponentUpdate,
    'operation' | 'component' | 'props' | 'children' | 'propName' | 'value'
  >
): ComponentTree | null {
  let updateObj: ComponentTree | null = source.component || null;

  if (source.operation === 'update_children' && source.children) {
    updateObj = { type: '', id: '', props: {}, children: source.children } as ComponentTree;
  } else if (source.operation === 'update_props' && (source.props || source.children)) {
    updateObj = {
      type: '',
      id: '',
      props: source.props || {},
      children: source.children || [],
    } as ComponentTree;
    // Flag whether children were explicitly provided in the message
    (updateObj as ComponentTree & { __hasChildren?: boolean }).__hasChildren =
      'children' in source && source.children !== undefined;
  } else if (source.operation === 'append_prop' && source.propName !== undefined) {
    updateObj = {
      type: '',
      id: '',
      props: { __propName: source.propName, __value: source.value },
      children: [],
    } as ComponentTree;
  }

  return updateObj;
}

/**
 * Hook for managing component tree and app state.
 */
export function useStateManager(initialTree?: ComponentTree) {
  const [state, setState] = useState<StateManagerState>({
    componentTree: initialTree || null,
    appState: {},
  });

  // Deferred side-effect queues flushed in useEffect after state commits
  // (never run external side effects inside React setState updaters!).
  const pendingPropSyncsRef = useRef<Map<string, unknown>>(new Map());
  const pendingValueSyncsRef = useRef<Map<string, unknown>>(new Map());

  useEffect(() => {
    if (pendingPropSyncsRef.current.size > 0) {
      const entries = Array.from(pendingPropSyncsRef.current.entries());
      pendingPropSyncsRef.current.clear();
      for (const [key, value] of entries) {
        propStore.set(key, value);
      }
    }

    if (pendingValueSyncsRef.current.size > 0) {
      const entries = Array.from(pendingValueSyncsRef.current.entries());
      pendingValueSyncsRef.current.clear();
      for (const [targetId, value] of entries) {
        refastBus.emit('refast:force-value-sync', { targetId, value });
      }
    }
  }, [state.componentTree]);

  /**
   * Update the entire component tree (unconditional replace).
   */
  const setComponentTree = useCallback((tree: ComponentTree) => {
    setState((s) => ({ ...s, componentTree: tree }));
  }, []);

  /**
   * Update the component tree using diff-and-merge when a previous tree exists
   * (used for reconnect `page_render` and `refresh` to preserve UI state).
   */
  const mergeComponentTree = useCallback((tree: ComponentTree) => {
    setState((s) => {
      if (!s.componentTree) {
        return { ...s, componentTree: tree };
      }
      const { tree: merged, changed } = diffAndMerge(s.componentTree, tree);
      if (!changed) {
        return s;
      }
      return { ...s, componentTree: merged };
    });
  }, []);

  /**
   * Update a specific component by ID.
   */
  const updateComponent = useCallback(
    (id: string, update: ComponentTree | null, operation: string = 'replace') => {
      setState((s) => {
        if (!s.componentTree) return s;

        const propSyncs: Array<[string, unknown]> = [];
        const newTree = applyUpdate(s.componentTree, id, update, operation, propSyncs);
        for (const [k, v] of propSyncs) {
          pendingPropSyncsRef.current.set(k, v);
        }
        if (newTree === s.componentTree) return s;
        return { ...s, componentTree: newTree };
      });
    },
    []
  );

  /**
   * Update app state (strips prototype-pollution keys).
   */
  const setAppState = useCallback((newState: Record<string, unknown>) => {
    const safeNewState = sanitizeRecord(newState);
    setState((s) => ({
      ...s,
      appState: { ...s.appState, ...safeNewState },
    }));
  }, []);

  /**
   * Get a value from app state (prototype-safe via own-property check).
   */
  const getAppState = useCallback(
    <T = unknown>(key: string, defaultValue?: T): T => {
      if (FORBIDDEN_KEYS.has(key) || !hasOwn(state.appState, key)) {
        return defaultValue as T;
      }
      return (state.appState[key] as T) ?? (defaultValue as T);
    },
    [state.appState]
  );

  /**
   * Handle an update message from the backend.
   */
  const handleUpdate = useCallback(
    (message: UpdateMessage) => {
      switch (message.type) {
        case 'update': {
          const componentUpdates = message.componentUpdates;
          if (componentUpdates && Array.isArray(componentUpdates)) {
            // Build ordered map OUTSIDE React's setState updater (pure & single-pass)
            const updatesMap = new Map<string, PendingUpdate[]>();
            const valueSyncs: Array<[string, unknown]> = [];

            for (const update of componentUpdates) {
              if (update.targetId && update.operation) {
                const updateObj = buildUpdatePayload(update);

                if (
                  update.operation === 'update_props' &&
                  update.props &&
                  hasOwn(update.props, 'value')
                ) {
                  valueSyncs.push([update.targetId, update.props.value]);
                }

                const existing = updatesMap.get(update.targetId);
                const pendingItem: PendingUpdate = {
                  update: updateObj,
                  operation: update.operation,
                };
                if (existing) {
                  existing.push(pendingItem);
                } else {
                  updatesMap.set(update.targetId, [pendingItem]);
                }
              }
            }

            if (updatesMap.size === 0) break;

            for (const [targetId, value] of valueSyncs) {
              pendingValueSyncsRef.current.set(targetId, value);
            }

            setState((s) => {
              if (!s.componentTree) return s;

              const propSyncs: Array<[string, unknown]> = [];
              const newTree = applyUpdates(s.componentTree, updatesMap, propSyncs);
              for (const [k, v] of propSyncs) {
                pendingPropSyncsRef.current.set(k, v);
              }
              if (newTree === s.componentTree) return s;
              return { ...s, componentTree: newTree };
            });
          } else if (message.targetId && message.operation) {
            const updateObj = buildUpdatePayload({
              operation: message.operation,
              component: message.component,
              props: message.props,
              children: message.children,
              propName: message.propName,
              value: message.value,
            });

            if (
              message.operation === 'update_props' &&
              message.props &&
              hasOwn(message.props, 'value')
            ) {
              pendingValueSyncsRef.current.set(message.targetId, message.props.value);
            }

            updateComponent(message.targetId, updateObj, message.operation);
          }
          break;
        }

        case 'state_update':
          if (message.state) {
            setAppState(message.state);
          }
          break;

        case 'navigate':
          if (message.path && typeof window !== 'undefined') {
            if (message.redirect) {
              const safeUrl = sanitizeNavigationUrl(message.path, true);
              if (!safeUrl) {
                console.warn('[Refast] Blocked unsafe redirect URL:', message.path);
                break;
              }
              if (message.target) {
                window.open(safeUrl, message.target, 'noopener,noreferrer');
              } else {
                window.location.href = safeUrl;
              }
            } else {
              const safeUrl = sanitizeNavigationUrl(message.path, false);
              if (!safeUrl) {
                console.warn('[Refast] Blocked unsafe or cross-origin navigate URL:', message.path);
                break;
              }
              try {
                window.history.pushState({}, '', safeUrl);
              } catch (error) {
                console.error('[Refast] Failed to pushState for URL:', safeUrl, error);
                break;
              }
              // Trigger a typed event for navigation
              refastBus.emit('refast:navigate', { path: safeUrl });
              // Handle scroll after navigation
              if (message.scroll_to != null) {
                const behavior = (message.scroll_behavior as ScrollBehavior | undefined) ?? 'instant';
                if (message.scroll_to === 'top') {
                  window.scrollTo({ top: 0, behavior });
                } else {
                  document.getElementById(message.scroll_to)?.scrollIntoView({ behavior });
                }
              }
            }
          }
          break;

        case 'toast':
          // Dispatch a typed toast event consumed by ToastManager.
          if (typeof window !== 'undefined') {
            refastBus.emit('refast:toast', {
              message: message.message,
              variant: message.variant as
                | 'default'
                | 'success'
                | 'error'
                | 'destructive'
                | 'warning'
                | 'info'
                | 'loading'
                | undefined,
              duration: message.duration,
              description: message.description,
              position: message.position as
                | 'top-left'
                | 'top-right'
                | 'bottom-left'
                | 'bottom-right'
                | 'top-center'
                | 'bottom-center'
                | undefined,
              dismissible: message.dismissible,
              close_button: message.close_button,
              invert: message.invert,
              icon: message.icon,
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              action: message.action as any,
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              cancel: message.cancel as any,
              id: message.id,
              component: message.component,
            });
          }
          break;

        case 'refresh':
          // Handle page refresh with optional component tree
          if (typeof window !== 'undefined') {
            if (message.component) {
              mergeComponentTree(message.component);
            } else {
              // Fallback: trigger a page refresh via HTTP request
              refastBus.emit('refast:refresh', {});
            }
          }
          break;
      }
    },
    [updateComponent, setAppState, mergeComponentTree]
  );

  return {
    componentTree: state.componentTree,
    appState: state.appState,
    setComponentTree,
    mergeComponentTree,
    updateComponent,
    setAppState,
    getAppState,
    handleUpdate,
  };
}

/**
 * Extract (or apply) prop-store syncs when the server updates a component's value
 * via `update_props` and the component has a `saveProp` binding on `onChange`.
 *
 * When `collector` is supplied (inside React state updaters), entries are collected
 * without mutating external state so they can be flushed safely in `useEffect`.
 */
function collectPropStoreSyncForComponent(
  tree: ComponentTree,
  newValue: unknown,
  collector?: Array<[string, unknown]>
): void {
  const onChange = tree.props?.on_change ?? tree.props?.onChange;
  if (
    onChange &&
    typeof onChange === 'object' &&
    'saveProp' in (onChange as Record<string, unknown>)
  ) {
    const saveProp = (onChange as Record<string, unknown>).saveProp;
    let targetKey: string | null = null;

    if (typeof saveProp === 'string') {
      targetKey = saveProp;
    } else if (typeof saveProp === 'object' && saveProp !== null) {
      const mapping = saveProp as Record<string, string>;
      if (hasOwn(mapping, 'value') && typeof mapping.value === 'string') {
        targetKey = mapping.value;
      }
    }

    if (targetKey && !FORBIDDEN_KEYS.has(targetKey)) {
      if (collector) {
        collector.push([targetKey, newValue]);
      } else {
        propStore.set(targetKey, newValue);
      }
    }
  }
}

/**
 * Apply a single operation to a matched node (returns updated node + flags).
 */
function applyOperationToNode(
  node: ComponentTree,
  update: ComponentTree | null,
  operation: string,
  propSyncCollector?: Array<[string, unknown]>
): { node: ComponentTree; replacedSubtree: boolean; replacedChildren: boolean } {
  switch (operation) {
    case 'replace':
      return {
        node: update || node,
        replacedSubtree: true,
        replacedChildren: true,
      };

    case 'update_props': {
      const rawProps = update?.props || {};
      const safeProps = sanitizeRecord(rawProps);
      if (hasOwn(safeProps, 'value')) {
        collectPropStoreSyncForComponent(node, safeProps.value, propSyncCollector);
      }
      const result: ComponentTree = {
        ...node,
        props: { ...node.props, ...safeProps },
      };
      const hasChildren = Boolean(
        (update as (ComponentTree & { __hasChildren?: boolean }) | null)?.__hasChildren
      );
      if (hasChildren) {
        result.children = update?.children || [];
      }
      return {
        node: result,
        replacedSubtree: false,
        replacedChildren: hasChildren,
      };
    }

    case 'update_children':
      return {
        node: {
          ...node,
          children: update?.children || [],
        },
        replacedSubtree: false,
        replacedChildren: true,
      };

    case 'remove':
      // Can't remove self, handled by parent
      return { node, replacedSubtree: false, replacedChildren: false };

    case 'append':
      if (update) {
        return {
          node: {
            ...node,
            children: [...(node.children || []), update],
          },
          replacedSubtree: false,
          replacedChildren: false,
        };
      }
      return { node, replacedSubtree: false, replacedChildren: false };

    case 'prepend':
      if (update) {
        return {
          node: {
            ...node,
            children: [update, ...(node.children || [])],
          },
          replacedSubtree: false,
          replacedChildren: false,
        };
      }
      return { node, replacedSubtree: false, replacedChildren: false };

    case 'append_prop': {
      const propName = update?.props?.__propName as string | undefined;
      const value = update?.props?.__value;
      if (!propName || FORBIDDEN_KEYS.has(propName)) {
        return { node, replacedSubtree: false, replacedChildren: false };
      }

      const currentValue = hasOwn(node.props, propName) ? node.props[propName] : undefined;
      let newValue: unknown;

      if (typeof currentValue === 'string' && typeof value === 'string') {
        newValue = currentValue + value;
      } else if (Array.isArray(currentValue)) {
        if (Array.isArray(value)) {
          newValue = [...currentValue, ...value];
        } else {
          newValue = [...currentValue, value];
        }
      } else if (currentValue === undefined || currentValue === null) {
        if (typeof value === 'string') {
          newValue = value;
        } else if (Array.isArray(value)) {
          newValue = value;
        } else {
          newValue = [value];
        }
      } else {
        newValue = value;
      }

      return {
        node: {
          ...node,
          props: { ...node.props, [propName]: newValue },
        },
        replacedSubtree: false,
        replacedChildren: false,
      };
    }

    default:
      return { node, replacedSubtree: false, replacedChildren: false };
  }
}

/**
 * Recursively apply a single-target update to any ComponentTree objects found within a
 * prop value (plain object, array, or ComponentTree-shaped object).
 */
function applyUpdateInPropValue(
  val: unknown,
  targetId: string,
  update: ComponentTree | null,
  operation: string,
  propSyncCollector?: Array<[string, unknown]>
): { value: unknown; changed: boolean } {
  if (val === null || val === undefined || typeof val !== 'object') {
    return { value: val, changed: false };
  }

  if (Array.isArray(val)) {
    let changed = false;
    const newArr: unknown[] = [];
    for (const item of val as unknown[]) {
      if (
        operation === 'remove' &&
        item !== null &&
        typeof item === 'object' &&
        !Array.isArray(item)
      ) {
        const obj = item as Record<string, unknown>;
        if (typeof obj.type === 'string' && obj.id === targetId) {
          changed = true;
          continue;
        }
      }
      const r = applyUpdateInPropValue(item, targetId, update, operation, propSyncCollector);
      if (r.changed) changed = true;
      newArr.push(r.value);
    }
    return { value: changed ? newArr : val, changed };
  }

  const obj = val as Record<string, unknown>;
  if (typeof obj.type === 'string' && 'id' in obj) {
    const updated = applyUpdate(
      obj as unknown as ComponentTree,
      targetId,
      update,
      operation,
      propSyncCollector
    );
    return { value: updated, changed: updated !== (obj as unknown) };
  }

  let changed = false;
  const newObj: Record<string, unknown> = {};
  for (const key of Object.keys(obj)) {
    if (FORBIDDEN_KEYS.has(key)) continue;
    const r = applyUpdateInPropValue(obj[key], targetId, update, operation, propSyncCollector);
    if (r.changed) changed = true;
    newObj[key] = r.value;
  }
  return { value: changed ? newObj : val, changed };
}

/**
 * Apply a single update operation to a component tree.
 */
export function applyUpdate(
  tree: ComponentTree,
  targetId: string,
  update: ComponentTree | null,
  operation: string,
  propSyncCollector?: Array<[string, unknown]>
): ComponentTree {
  if (tree.id === targetId) {
    return applyOperationToNode(tree, update, operation, propSyncCollector).node;
  }

  const currentChildren = tree.children || [];
  let hasChanges = false;
  const newChildren: (ComponentTree | string)[] = [];

  for (const child of currentChildren) {
    if (typeof child === 'string') {
      newChildren.push(child);
      continue;
    }

    if (operation === 'remove' && child.id === targetId) {
      hasChanges = true;
      continue;
    }

    const updatedChild = applyUpdate(child, targetId, update, operation, propSyncCollector);
    if (updatedChild !== child) {
      hasChanges = true;
    }
    newChildren.push(updatedChild);
  }

  if (hasChanges) {
    return {
      ...tree,
      children: newChildren,
    };
  }

  // Also search through props values for embedded ComponentTree objects
  const currentProps = tree.props as Record<string, unknown> | undefined;
  if (currentProps) {
    let propsChanged = false;
    const newProps: Record<string, unknown> = {};
    for (const key of Object.keys(currentProps)) {
      if (FORBIDDEN_KEYS.has(key)) continue;
      const r = applyUpdateInPropValue(
        currentProps[key],
        targetId,
        update,
        operation,
        propSyncCollector
      );
      if (r.changed) propsChanged = true;
      newProps[key] = r.value;
    }
    if (propsChanged) {
      return { ...tree, props: newProps as ComponentTree['props'] };
    }
  }

  return tree;
}

/**
 * Find a component by ID in the tree.
 */
export function findComponent(tree: ComponentTree, id: string): ComponentTree | null {
  if (tree.id === id) {
    return tree;
  }

  for (const child of tree.children || []) {
    if (typeof child !== 'string') {
      const found = findComponent(child, id);
      if (found) {
        return found;
      }
    }
  }

  for (const val of Object.values((tree.props as Record<string, unknown>) || {})) {
    const found = findComponentInPropValue(val, id);
    if (found) return found;
  }

  return null;
}

function findComponentInPropValue(val: unknown, id: string): ComponentTree | null {
  if (val === null || val === undefined || typeof val !== 'object') return null;
  if (Array.isArray(val)) {
    for (const item of val as unknown[]) {
      const found = findComponentInPropValue(item, id);
      if (found) return found;
    }
    return null;
  }
  const obj = val as Record<string, unknown>;
  if (typeof obj.type === 'string' && 'id' in obj) {
    return findComponent(obj as unknown as ComponentTree, id);
  }
  for (const v of Object.values(obj)) {
    const found = findComponentInPropValue(v, id);
    if (found) return found;
  }
  return null;
}

/**
 * Get the path to a component in the tree.
 */
export function getComponentPath(
  tree: ComponentTree,
  id: string,
  path: string[] = []
): string[] | null {
  if (tree.id === id) {
    return [...path, id];
  }

  for (const child of tree.children || []) {
    if (typeof child !== 'string') {
      const found = getComponentPath(child, id, [...path, tree.id]);
      if (found) {
        return found;
      }
    }
  }

  for (const val of Object.values((tree.props as Record<string, unknown>) || {})) {
    const found = getComponentPathInPropValue(val, id, [...path, tree.id]);
    if (found) return found;
  }

  return null;
}

function getComponentPathInPropValue(
  val: unknown,
  id: string,
  path: string[]
): string[] | null {
  if (val === null || val === undefined || typeof val !== 'object') return null;
  if (Array.isArray(val)) {
    for (const item of val as unknown[]) {
      const found = getComponentPathInPropValue(item, id, path);
      if (found) return found;
    }
    return null;
  }
  const obj = val as Record<string, unknown>;
  if (typeof obj.type === 'string' && 'id' in obj) {
    return getComponentPath(obj as unknown as ComponentTree, id, path);
  }
  for (const v of Object.values(obj)) {
    const found = getComponentPathInPropValue(v, id, path);
    if (found) return found;
  }
  return null;
}

function hasRemoveOp(updates: PendingUpdate[]): boolean {
  return updates.some((u) => u.operation === 'remove');
}

/**
 * Apply multiple update operations to a component tree in a single pass.
 *
 * Accepts either `Map<string, PendingUpdate[]>` (ordered per-target queue so
 * duplicate `targetId` updates like batched streaming `append_prop` all apply)
 * or legacy `Map<string, PendingUpdate>`.
 */
export function applyUpdates(
  tree: ComponentTree,
  updatesMap: Map<string, PendingUpdate | PendingUpdate[]>,
  propSyncCollector?: Array<[string, unknown]>
): ComponentTree {
  if (updatesMap.size === 0) return tree;

  // Clone into a mutable working map of arrays so resolved targets are removed
  // as soon as they are applied, avoiding unnecessary child/prop traversals.
  const pending = new Map<string, PendingUpdate[]>();
  updatesMap.forEach((value, key) => {
    pending.set(key, Array.isArray(value) ? [...value] : [value]);
  });

  return applyUpdatesInternal(tree, pending, propSyncCollector);
}

function applyUpdatesInternal(
  tree: ComponentTree,
  pending: Map<string, PendingUpdate[]>,
  propSyncCollector?: Array<[string, unknown]>
): ComponentTree {
  if (pending.size === 0) return tree;

  let currentTree = tree;
  let replacedSubtree = false;
  let replacedChildren = false;

  // Apply all queued updates targeting this node sequentially
  const targetUpdates = pending.get(tree.id);
  if (targetUpdates) {
    pending.delete(tree.id);
    for (const { update, operation } of targetUpdates) {
      const applied = applyOperationToNode(currentTree, update, operation, propSyncCollector);
      currentTree = applied.node;
      if (applied.replacedSubtree) {
        replacedSubtree = true;
        replacedChildren = true;
      } else if (applied.replacedChildren) {
        replacedChildren = true;
      }
    }
  }

  // Do NOT recurse into a newly replaced subtree or traverse further once all targets are resolved
  if (replacedSubtree || pending.size === 0) {
    return currentTree;
  }

  // Recursively apply updates to children unless children were just replaced
  let resultTree = currentTree;
  if (!replacedChildren && currentTree.children && currentTree.children.length > 0) {
    let hasChanges = false;
    const newChildren: (ComponentTree | string)[] = [];

    for (const child of currentTree.children) {
      if (typeof child === 'string' || pending.size === 0) {
        newChildren.push(child);
        continue;
      }

      const childUpdates = pending.get(child.id);
      if (childUpdates && hasRemoveOp(childUpdates)) {
        pending.delete(child.id);
        hasChanges = true;
        continue;
      }

      const updatedChild = applyUpdatesInternal(child, pending, propSyncCollector);
      if (updatedChild !== child) {
        hasChanges = true;
      }
      newChildren.push(updatedChild);
    }

    if (hasChanges) {
      resultTree = {
        ...currentTree,
        children: newChildren,
      };
    }
  }

  // Stop before deep prop scanning if all pending updates have already been resolved
  if (pending.size === 0) {
    return resultTree;
  }

  // Search through props values for embedded ComponentTree objects
  const currentProps = resultTree.props as Record<string, unknown> | undefined;
  if (currentProps) {
    let propsChanged = false;
    const newProps: Record<string, unknown> = {};
    for (const key of Object.keys(currentProps)) {
      if (FORBIDDEN_KEYS.has(key)) continue;
      if (pending.size === 0) {
        newProps[key] = currentProps[key];
        continue;
      }
      const r = applyUpdatesInPropValue(currentProps[key], pending, propSyncCollector);
      if (r.changed) propsChanged = true;
      newProps[key] = r.value;
    }
    if (propsChanged) {
      resultTree = { ...resultTree, props: newProps as ComponentTree['props'] };
    }
  }

  return resultTree;
}

function applyUpdatesInPropValue(
  val: unknown,
  pending: Map<string, PendingUpdate[]>,
  propSyncCollector?: Array<[string, unknown]>
): { value: unknown; changed: boolean } {
  if (pending.size === 0 || val === null || val === undefined || typeof val !== 'object') {
    return { value: val, changed: false };
  }

  if (Array.isArray(val)) {
    let changed = false;
    const newArr: unknown[] = [];
    for (const item of val as unknown[]) {
      if (pending.size === 0) {
        newArr.push(item);
        continue;
      }
      if (item !== null && typeof item === 'object' && !Array.isArray(item)) {
        const obj = item as Record<string, unknown>;
        if (typeof obj.type === 'string' && typeof obj.id === 'string') {
          const itemUpdates = pending.get(obj.id);
          if (itemUpdates && hasRemoveOp(itemUpdates)) {
            pending.delete(obj.id);
            changed = true;
            continue;
          }
        }
      }
      const r = applyUpdatesInPropValue(item, pending, propSyncCollector);
      if (r.changed) changed = true;
      newArr.push(r.value);
    }
    return { value: changed ? newArr : val, changed };
  }

  const obj = val as Record<string, unknown>;
  if (typeof obj.type === 'string' && 'id' in obj) {
    const updated = applyUpdatesInternal(obj as unknown as ComponentTree, pending, propSyncCollector);
    return { value: updated, changed: updated !== (obj as unknown) };
  }

  let changed = false;
  const newObj: Record<string, unknown> = {};
  for (const key of Object.keys(obj)) {
    if (FORBIDDEN_KEYS.has(key)) continue;
    if (pending.size === 0) {
      newObj[key] = obj[key];
      continue;
    }
    const r = applyUpdatesInPropValue(obj[key], pending, propSyncCollector);
    if (r.changed) changed = true;
    newObj[key] = r.value;
  }
  return { value: changed ? newObj : val, changed };
}
