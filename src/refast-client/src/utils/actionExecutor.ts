/**
 * Shared action executor utilities.
 *
 * These are extracted from ComponentRenderer so they can also be used by
 * ToastManager (and any future consumer) without duplicating logic.
 */

import {
  AnyActionRef,
  CallbackRef,
  JsCallbackRef,
  BoundMethodCallbackRef,
  SavePropRef,
  ChainedActionRef,
} from '../types';
import { debounce, throttle, assertNever, isSafeObjectKey } from '../utils';
import { propStore, PropStoreInterface } from '../state/PropStore';
import { applySaveProp } from './propStoreUtils';
import { refastJsHelper } from './refastJsHelper';
import { refastBus } from './eventBus';

// ---------------------------------------------------------------------------
// Event manager interface
// ---------------------------------------------------------------------------

export interface EventManagerInterface {
  invokeCallback: (
    callbackId: string,
    data: Record<string, unknown>,
    eventData?: Record<string, unknown>,
  ) => void | Promise<void>;
}

// ---------------------------------------------------------------------------
// Safe bound-method registry (CRIT-06 / contracts.md §5)
// ---------------------------------------------------------------------------

type BoundMethodFn = (...args: unknown[]) => unknown;

/**
 * WeakMap storing explicitly registered custom component methods per DOM element.
 * Entries are garbage-collected automatically when elements leave the DOM.
 */
const boundMethodRegistry = new WeakMap<HTMLElement, Record<string, BoundMethodFn>>();

/**
 * Strict allowlist of safe native DOM methods that may be invoked via
 * `bound_method_call` / `BoundJsCallback` without explicit component registration.
 *
 * Dangerous DOM gadgets (`insertAdjacentHTML`, `setAttribute`, `remove`,
 * `innerHTML`, `outerHTML`, `submit`, `constructor`, `__proto__`, etc.) are
 * intentionally excluded and rejected.
 */
export const SAFE_NATIVE_DOM_METHODS: ReadonlySet<string> = new Set([
  'focus',
  'blur',
  'click',
  'scrollIntoView',
  'scrollTo',
  'scrollBy',
  'select',
  'reset',
  'play',
  'pause',
  'showModal',
  'close',
  'stepUp',
  'stepDown',
  'checkValidity',
  'reportValidity',
]);

/**
 * Register custom component methods on a DOM element so they can be safely
 * invoked via `invokeSafeBoundMethod` / `bound_method_call`.
 *
 * Returns a cleanup function suitable for use in a React `useEffect`.
 */
export function registerBoundMethods(
  el: HTMLElement | null,
  methods: Record<string, BoundMethodFn>,
): () => void {
  if (!el) return () => {};

  let registryEntry = boundMethodRegistry.get(el);
  if (!registryEntry) {
    registryEntry = Object.create(null) as Record<string, BoundMethodFn>;
    boundMethodRegistry.set(el, registryEntry);
  }

  const registeredKeys: string[] = [];
  for (const [name, fn] of Object.entries(methods)) {
    if (isSafeObjectKey(name) && typeof fn === 'function') {
      registryEntry[name] = fn;
      registeredKeys.push(name);
    }
  }

  return () => {
    const current = boundMethodRegistry.get(el);
    if (!current) return;
    for (const key of registeredKeys) {
      if (current[key] === methods[key]) {
        delete current[key];
      }
    }
  };
}

/**
 * Safely invoke a method on the DOM element with ID `targetId`.
 *
 * Only methods that are either:
 *   1. Explicitly registered for that element via `registerBoundMethods`, OR
 *   2. In `SAFE_NATIVE_DOM_METHODS`
 * are permitted. All other method names (including prototype properties and
 * dangerous DOM sinks such as `insertAdjacentHTML`, `setAttribute`, `remove`,
 * `submit`) are rejected cleanly.
 *
 * @returns `true` if a permitted method was found and invoked without throwing;
 *   `false` otherwise.
 */
export function invokeSafeBoundMethod(
  targetId: string,
  methodName: string,
  positionalArgs: unknown[] = [],
  kwargs: Record<string, unknown> = {},
): boolean {
  if (!targetId || !methodName || !isSafeObjectKey(methodName)) {
    console.warn(`[Refast] Blocked invalid bound method '${methodName}' on element '${targetId}'`);
    if (typeof window !== 'undefined' && window.__REFAST_DEBUG__) {
      refastBus.emit('refast:debug-error', {
        type: 'Blocked Bound Method',
        message: `Blocked invalid bound method '${methodName}' on element '${targetId}'`,
        timestamp: Date.now(),
        details: { targetId, methodName },
      });
    }
    return false;
  }

  try {
    const element = document.getElementById(targetId);
    if (!element) {
      console.warn(`[Refast] Element with id '${targetId}' not found`);
      if (typeof window !== 'undefined' && window.__REFAST_DEBUG__) {
        refastBus.emit('refast:debug-error', {
          type: 'Missing Component ID',
          message: `Element with ID '${targetId}' not found in the DOM`,
          timestamp: Date.now(),
          details: { targetId, methodName },
        });
      }
      return false;
    }

    const safePositional = Array.isArray(positionalArgs) ? positionalArgs : [];
    const safeKwargs =
      kwargs && typeof kwargs === 'object' && !Array.isArray(kwargs) ? kwargs : {};
    const hasKwargs = Object.keys(safeKwargs).length > 0;
    const allArgs = hasKwargs ? [...safePositional, safeKwargs] : safePositional;

    // 1. Check explicitly registered component methods in the WeakMap
    const registered = boundMethodRegistry.get(element);
    if (
      registered &&
      Object.prototype.hasOwnProperty.call(registered, methodName) &&
      typeof registered[methodName] === 'function'
    ) {
      const method = registered[methodName];
      if (allArgs.length === 0) {
        method.call(element);
      } else if (allArgs.length === 1) {
        method.call(element, allArgs[0]);
      } else {
        method.apply(element, allArgs);
      }
      return true;
    }

    // 2. Check strict allowlist of safe native DOM methods
    if (!SAFE_NATIVE_DOM_METHODS.has(methodName)) {
      console.warn(
        `[Refast] Blocked disallowed bound method '${methodName}' on element '${targetId}'`,
      );
      if (typeof window !== 'undefined' && window.__REFAST_DEBUG__) {
        refastBus.emit('refast:debug-error', {
          type: 'Blocked Bound Method',
          message: `Method '${methodName}' is not registered or allowlisted on element '${targetId}'`,
          timestamp: Date.now(),
          details: { targetId, methodName },
        });
      }
      return false;
    }

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const nativeMethod = (element as any)[methodName];
    if (typeof nativeMethod === 'function') {
      if (allArgs.length === 0) {
        nativeMethod.call(element);
      } else if (allArgs.length === 1) {
        nativeMethod.call(element, allArgs[0]);
      } else {
        nativeMethod.apply(element, allArgs);
      }
      return true;
    }

    console.warn(`[Refast] Method '${methodName}' not found on element '${targetId}'`);
    if (typeof window !== 'undefined' && window.__REFAST_DEBUG__) {
      refastBus.emit('refast:debug-error', {
        type: 'Missing Bound Method',
        message: `Method '${methodName}' not found on element with ID '${targetId}'`,
        timestamp: Date.now(),
        details: { targetId, methodName },
      });
    }
    return false;
  } catch (error) {
    console.error('[Refast] Error calling bound method:', error);
    console.error('[Refast] Target:', targetId, 'Method:', methodName);
    if (typeof window !== 'undefined' && window.__REFAST_DEBUG__) {
      refastBus.emit('refast:debug-error', {
        type: 'Bound Method Exception',
        message: error instanceof Error ? error.message : String(error),
        timestamp: Date.now(),
        details: {
          targetId,
          methodName,
          stack: error instanceof Error ? error.stack : undefined,
        },
      });
    }
    return false;
  }
}

// ---------------------------------------------------------------------------
// Type guards
// ---------------------------------------------------------------------------

// Overload accepting AnyActionRef enables TypeScript to narrow the false
// branch when these guards are used in if/else chains, giving compile-time
// exhaustiveness without requiring a discriminant field on the types.
export function isCallbackRef(value: AnyActionRef): value is CallbackRef;
export function isCallbackRef(value: unknown): value is CallbackRef;
export function isCallbackRef(value: unknown): value is CallbackRef {
  return typeof value === 'object' && value !== null && 'callbackId' in value;
}

export function isJsCallbackRef(value: AnyActionRef): value is JsCallbackRef;
export function isJsCallbackRef(value: unknown): value is JsCallbackRef;
export function isJsCallbackRef(value: unknown): value is JsCallbackRef {
  return typeof value === 'object' && value !== null && 'jsFunction' in value;
}

export function isBoundMethodCallbackRef(value: AnyActionRef): value is BoundMethodCallbackRef;
export function isBoundMethodCallbackRef(value: unknown): value is BoundMethodCallbackRef;
export function isBoundMethodCallbackRef(value: unknown): value is BoundMethodCallbackRef {
  return (
    typeof value === 'object' &&
    value !== null &&
    'boundMethod' in value &&
    typeof (value as BoundMethodCallbackRef).boundMethod === 'object' &&
    (value as BoundMethodCallbackRef).boundMethod !== null &&
    'targetId' in (value as BoundMethodCallbackRef).boundMethod &&
    'methodName' in (value as BoundMethodCallbackRef).boundMethod
  );
}

export function isSavePropRef(value: AnyActionRef): value is SavePropRef;
export function isSavePropRef(value: unknown): value is SavePropRef;
export function isSavePropRef(value: unknown): value is SavePropRef {
  return typeof value === 'object' && value !== null && 'saveProp' in value;
}

export function isChainedActionRef(value: AnyActionRef): value is ChainedActionRef;
export function isChainedActionRef(value: unknown): value is ChainedActionRef;
export function isChainedActionRef(value: unknown): value is ChainedActionRef {
  return (
    typeof value === 'object' &&
    value !== null &&
    'chain' in value &&
    Array.isArray((value as ChainedActionRef).chain)
  );
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * Resolve prop store values for a callback's `props` list.
 * Supports exact key matches and regex patterns.
 * Rejects prototype-polluting keys (`__proto__`, `constructor`, `prototype`).
 *
 * @param props   - List of prop store keys or regex patterns.
 * @param store   - Prop store instance (defaults to the global singleton; injectable for tests).
 */
export function resolveProps(
  props: string[],
  store: PropStoreInterface = propStore,
): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  const allStoreKeys = store.keys();

  for (const pattern of props) {
    if (!isSafeObjectKey(pattern)) continue;
    const isRegex = /[\\^$.*+?()[\]{}|]/.test(pattern);
    if (isRegex) {
      try {
        const regex = new RegExp(`^${pattern}$`);
        for (const key of allStoreKeys) {
          if (!isSafeObjectKey(key)) continue;
          if (regex.test(key)) {
            const value = store.get(key);
            if (value !== undefined) {
              result[key] = value;
            }
          }
        }
      } catch {
        console.warn(`[Refast] Invalid regex pattern in props: ${pattern}`);
        const value = store.get(pattern);
        if (value !== undefined) {
          result[pattern] = value;
        }
      }
    } else {
      const value = store.get(pattern);
      if (value !== undefined) {
        result[pattern] = value;
      }
    }
  }
  return result;
}

/**
 * Wrap a function with debounce/throttle if configured.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function applyTimingControls<T extends (...args: any[]) => any>(
  fn: T,
  debounceMs?: number,
  throttleMs?: number,
): T {
  let result: (...args: unknown[]) => unknown = fn;
  if (debounceMs && debounceMs > 0) {
    result = debounce(result, debounceMs);
  }
  if (throttleMs && throttleMs > 0) {
    result = throttle(result, throttleMs);
  }
  return result as T;
}

/**
 * Internal async-aware timing wrapper that preserves Promise resolution across
 * debounce and throttle boundaries so `ChainedAction(mode="serial")` waits for
 * debounced or async steps before proceeding.
 *
 * Returns `true` when the wrapped action executed, or `false` when an
 * invocation was superseded by a newer debounce call or skipped by throttle.
 */
function wrapAsyncWithTiming<Args extends unknown[]>(
  fn: (...args: Args) => void | Promise<void>,
  debounceMs?: number,
  throttleMs?: number,
): (...args: Args) => Promise<boolean> {
  let wrapped: (...args: Args) => Promise<boolean> = async (...args: Args) => {
    await fn(...args);
    return true;
  };

  if (debounceMs && debounceMs > 0) {
    const inner = wrapped;
    let timeoutId: ReturnType<typeof setTimeout> | undefined;
    let pendingResolve: ((executed: boolean) => void) | null = null;

    wrapped = (...args: Args) => {
      if (timeoutId !== undefined) {
        clearTimeout(timeoutId);
        timeoutId = undefined;
      }
      if (pendingResolve) {
        // Settle the superseded call as not-executed so serial chains stop
        // cleanly without dangling promises or premature downstream runs.
        pendingResolve(false);
        pendingResolve = null;
      }

      return new Promise<boolean>((resolve) => {
        pendingResolve = resolve;
        timeoutId = setTimeout(() => {
          timeoutId = undefined;
          const finish = pendingResolve;
          pendingResolve = null;
          Promise.resolve(inner(...args))
            .then((executed) => finish?.(executed))
            .catch((err) => {
              console.error('[Refast] Error in debounced action:', err);
              finish?.(false);
            });
        }, debounceMs);
      });
    };
  }

  if (throttleMs && throttleMs > 0) {
    const inner = wrapped;
    let lastCall = 0;

    wrapped = (...args: Args) => {
      const now = Date.now();
      if (now - lastCall < throttleMs) {
        return Promise.resolve(false);
      }
      lastCall = now;
      return inner(...args);
    };
  }

  return wrapped;
}

// ---------------------------------------------------------------------------
// Executors
// ---------------------------------------------------------------------------

/** Maximum nesting depth for recursive `ChainedActionRef` trees. */
const MAX_CHAIN_DEPTH = 32;

type InternalActionExecutor = (
  eventData: Record<string, unknown>,
  rawArgs: unknown[],
) => Promise<boolean>;

function buildSingleActionExecutor(
  ref: AnyActionRef,
  eventManager: EventManagerInterface,
  store: PropStoreInterface,
  depth: number,
  ancestors: Set<AnyActionRef>,
): InternalActionExecutor {
  if (isChainedActionRef(ref)) {
    return buildChainedActionExecutor(ref, eventManager, store, depth, ancestors);
  }

  if (isSavePropRef(ref)) {
    const { saveProp, debounce: d, throttle: t } = ref;
    return wrapAsyncWithTiming(
      (eventData: Record<string, unknown>) => {
        applySaveProp(saveProp, eventData, store);
      },
      d,
      t,
    );
  }

  if (isCallbackRef(ref)) {
    const { callbackId, boundArgs, props, debounce: d, throttle: t } = ref;
    return wrapAsyncWithTiming(
      async (eventData: Record<string, unknown>) => {
        let propsData: Record<string, unknown> = {};
        if (props && props.length > 0) {
          propsData = resolveProps(props, store);
        }
        await eventManager.invokeCallback(callbackId, { ...propsData, ...boundArgs }, eventData);
      },
      d,
      t,
    );
  }

  if (isJsCallbackRef(ref)) {
    const { jsFunction, boundArgs, debounce: d, throttle: t } = ref;
    return wrapAsyncWithTiming(
      async (eventData: Record<string, unknown>, rawArgs: unknown[]) => {
        try {
          let element: HTMLElement | null = null;
          if (rawArgs[0] && typeof rawArgs[0] === 'object' && 'target' in rawArgs[0]) {
            element = (rawArgs[0] as { target: HTMLElement }).target;
          }
          // eslint-disable-next-line no-new-func
          const fn = new Function('event', 'args', 'element', 'refast', jsFunction);
          await fn(eventData, boundArgs, element, refastJsHelper);
        } catch (error) {
          console.error('[Refast] Error executing JavaScript callback:', error);
          console.error('[Refast] Code:', jsFunction);
          if (typeof window !== 'undefined' && window.__REFAST_DEBUG__) {
            refastBus.emit('refast:debug-error', {
              type: 'JavaScript Callback Exception',
              message: error instanceof Error ? error.message : String(error),
              timestamp: Date.now(),
              details: {
                code: jsFunction,
                stack: error instanceof Error ? error.stack : undefined,
              },
            });
          }
        }
      },
      d,
      t,
    );
  }

  if (isBoundMethodCallbackRef(ref)) {
    const { boundMethod, debounce: d, throttle: t } = ref;
    const { targetId, methodName, args: positionalArgs = [], kwargs = {} } = boundMethod;
    return wrapAsyncWithTiming(
      () => {
        invokeSafeBoundMethod(targetId, methodName, positionalArgs, kwargs);
      },
      d,
      t,
    );
  }

  // Every member of AnyActionRef is handled above. TypeScript sees `ref: never`
  // here thanks to the AnyActionRef overloads on the type guards above.
  // At runtime this throws instead of silently returning a no-op.
  assertNever(ref);
}

function buildChainedActionExecutor(
  ref: ChainedActionRef,
  eventManager: EventManagerInterface,
  store: PropStoreInterface,
  depth: number,
  ancestors: Set<AnyActionRef>,
): InternalActionExecutor {
  if (ancestors.has(ref)) {
    console.warn('[Refast] Circular ChainedAction detected; ignoring recursive cycle.');
    return async () => false;
  }
  if (depth >= MAX_CHAIN_DEPTH) {
    console.warn(
      `[Refast] Maximum ChainedAction depth (${MAX_CHAIN_DEPTH}) exceeded; ignoring nested chain.`,
    );
    return async () => false;
  }

  ancestors.add(ref);
  let executors: InternalActionExecutor[];
  try {
    executors = ref.chain.map((action) =>
      buildSingleActionExecutor(action, eventManager, store, depth + 1, ancestors),
    );
  } finally {
    ancestors.delete(ref);
  }

  const mode = ref.mode || 'serial';

  return async (eventData, rawArgs) => {
    if (mode === 'parallel') {
      const results = await Promise.all(executors.map((exec) => exec(eventData, rawArgs)));
      return results.some(Boolean);
    }

    for (const exec of executors) {
      const executed = await exec(eventData, rawArgs);
      if (!executed) {
        // A debounced step was superseded or a throttled step was skipped;
        // do not fire downstream serial actions out of order.
        return false;
      }
    }
    return true;
  };
}

/**
 * Create an executor for a single action ref.
 * Returns an async function that receives pre-extracted eventData and raw args.
 *
 * @param ref          - The action ref to execute.
 * @param eventManager - Event manager used to invoke Python callbacks.
 * @param store        - Prop store instance (defaults to the global singleton; injectable for tests).
 */
export function createSingleActionExecutor(
  ref: AnyActionRef,
  eventManager: EventManagerInterface,
  store: PropStoreInterface = propStore,
): (eventData: Record<string, unknown>, rawArgs: unknown[]) => Promise<void> {
  const internal = buildSingleActionExecutor(ref, eventManager, store, 0, new Set());
  return async (eventData, rawArgs) => {
    await internal(eventData, rawArgs);
  };
}

/**
 * Create an executor for a chained action (serial or parallel).
 *
 * @param store - Prop store instance forwarded to each sub-executor.
 */
export function createChainedActionExecutor(
  ref: ChainedActionRef,
  eventManager: EventManagerInterface,
  store: PropStoreInterface = propStore,
): (eventData: Record<string, unknown>, rawArgs: unknown[]) => Promise<void> {
  const internal = buildChainedActionExecutor(ref, eventManager, store, 0, new Set());
  return async (eventData, rawArgs) => {
    await internal(eventData, rawArgs);
  };
}
