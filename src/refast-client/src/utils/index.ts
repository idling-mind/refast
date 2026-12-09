import { type ClassValue, clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * Merge class names with Tailwind CSS classes.
 */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/**
 * Object keys forbidden from dynamic property assignment / lookup to prevent
 * prototype pollution.
 */
const FORBIDDEN_OBJECT_KEYS: ReadonlySet<string> = new Set([
  '__proto__',
  'constructor',
  'prototype',
]);

/**
 * Returns true if `key` is safe to read/write on a plain object (i.e. not
 * `__proto__`, `constructor`, or `prototype`).
 */
export function isSafeObjectKey(key: string): boolean {
  return !FORBIDDEN_OBJECT_KEYS.has(key);
}

/**
 * Debounced function wrapper with a `.cancel()` method to clear pending timers.
 */
export type DebouncedFunction<T extends (...args: unknown[]) => void> = T & {
  cancel: () => void;
};

/**
 * Simple debounce implementation with `.cancel()` support.
 */
export function debounce<T extends (...args: unknown[]) => void>(
  fn: T,
  delay: number
): DebouncedFunction<T> {
  let timeoutId: ReturnType<typeof setTimeout> | undefined;

  const debounced = ((...args: unknown[]) => {
    if (timeoutId !== undefined) {
      clearTimeout(timeoutId);
    }
    timeoutId = setTimeout(() => {
      timeoutId = undefined;
      fn(...args);
    }, delay);
  }) as DebouncedFunction<T>;

  debounced.cancel = () => {
    if (timeoutId !== undefined) {
      clearTimeout(timeoutId);
      timeoutId = undefined;
    }
  };

  return debounced;
}

/**
 * Simple throttle implementation.
 */
export function throttle<T extends (...args: unknown[]) => void>(
  fn: T,
  delay: number
): T {
  let lastCall = 0;

  return ((...args: unknown[]) => {
    const now = Date.now();
    if (now - lastCall >= delay) {
      lastCall = now;
      fn(...args);
    }
  }) as T;
}

/**
 * Generate a unique ID.
 */
export function generateId(prefix: string = 'refast'): string {
  return `${prefix}-${Math.random().toString(36).substring(2, 11)}`;
}

/**
 * Check if a value is a plain object.
 */
export function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/**
 * Deep merge two objects safely without prototype pollution.
 */
export function deepMerge<
  T extends Record<string, unknown>,
  S extends Record<string, unknown>
>(
  target: T,
  source: S
): T & S {
  const result: Record<string, unknown> = {};

  for (const key of Object.keys(target)) {
    if (!isSafeObjectKey(key)) continue;
    result[key] = target[key];
  }

  for (const key of Object.keys(source)) {
    if (!isSafeObjectKey(key)) continue;
    const sourceValue = source[key];
    const targetValue = Object.prototype.hasOwnProperty.call(result, key)
      ? result[key]
      : undefined;

    if (isPlainObject(sourceValue) && isPlainObject(targetValue)) {
      result[key] = deepMerge(
        targetValue as Record<string, unknown>,
        sourceValue as Record<string, unknown>
      );
    } else if (sourceValue !== undefined) {
      result[key] = sourceValue;
    }
  }

  return result as T & S;
}

export interface SanitizeUrlOptions {
  /** Allow external origins (default: true). */
  allowExternal?: boolean;
  /** Allow protocol-relative URLs such as `//cdn.example.com` (default: false). */
  allowProtocolRelative?: boolean;
  /** Allow `mailto:` URLs (default: true). */
  allowMailto?: boolean;
  /** Allow `tel:` URLs (default: true). */
  allowTel?: boolean;
  /** Allow `#fragment` hash URLs (default: true). */
  allowHash?: boolean;
  /** Allow `blob:` URLs (default: false). */
  allowBlob?: boolean;
  /** Value returned when a URL is rejected or empty (default: ''). */
  fallback?: string;
}

const CONTROL_CHARS_RE = /[\u0000-\u001F\u007F]+/g;
const BACKSLASH_PROTOCOL_RE = /^(?:\\\\|\/\\|\\\/)/;

/**
 * Sanitize a URL before assigning to `href`, `src`, `window.open`, or history APIs.
 *
 * Strips ASCII control characters and surrounding whitespace, allows safe relative
 * URLs (`/path`, `./path`, `../path`, `?query`, `#anchor`), and restricts absolute URLs
 * to `http:` / `https:` (plus optional `mailto:`, `tel:`, `blob:`). Always rejects
 * `javascript:`, `vbscript:`, `data:`, and backslash protocol-relative bypasses
 * (`/\evil.com`, `\\evil.com`, `\/evil.com`). Rejects `//...` protocol-relative URLs
 * unless both `allowExternal` and `allowProtocolRelative` are `true`.
 */
export function sanitizeUrl(
  url?: string,
  options?: SanitizeUrlOptions
): string {
  const {
    allowExternal = true,
    allowProtocolRelative = false,
    allowMailto = true,
    allowTel = true,
    allowHash = true,
    allowBlob = false,
    fallback = '',
  } = options ?? {};

  if (typeof url !== 'string') {
    return fallback;
  }

  // Remove ASCII control characters (prevents obfuscated schemes like java\tscript:
  // and CRLF injection) and trim whitespace.
  const cleaned = url.replace(CONTROL_CHARS_RE, '').trim();
  if (!cleaned) {
    return fallback;
  }

  // Hash-only anchor URL
  if (cleaned.startsWith('#')) {
    return allowHash ? cleaned : fallback;
  }

  // Always block backslash protocol-relative tricks (/\evil.com, \\evil.com, \/evil.com)
  if (BACKSLASH_PROTOCOL_RE.test(cleaned)) {
    return fallback;
  }

  // Block protocol-relative URLs (e.g. //evil.com) unless explicitly allowed
  if (cleaned.startsWith('//') && (!allowExternal || !allowProtocolRelative)) {
    return fallback;
  }

  const baseOrigin =
    typeof window !== 'undefined' &&
    window.location?.origin &&
    window.location.origin !== 'null'
      ? window.location.origin
      : 'https://refast.local';

  let parsed: URL;
  try {
    parsed = new URL(cleaned, baseOrigin);
  } catch {
    return fallback;
  }

  const protocol = parsed.protocol.toLowerCase();

  if (protocol === 'http:' || protocol === 'https:') {
    if (!allowExternal && parsed.origin !== baseOrigin) {
      return fallback;
    }
    return cleaned;
  }

  if (protocol === 'mailto:') {
    return allowMailto ? cleaned : fallback;
  }

  if (protocol === 'tel:') {
    return allowTel ? cleaned : fallback;
  }

  if (protocol === 'blob:') {
    return allowBlob ? cleaned : fallback;
  }

  return fallback;
}

/**
 * Compile-time exhaustiveness check for discriminated union switch / if-else
 * chains.
 *
 * Pass the "impossible" value in the default / else branch.  TypeScript will
 * flag any unhandled union member as a type error before the build completes.
 * At runtime it throws, turning silent no-ops into loud, traceable failures.
 *
 * @example
 * function handle(ref: AnyActionRef) {
 *   if (isCallbackRef(ref)) { ... }
 *   else if (isSavePropRef(ref)) { ... }
 *   // …all branches covered…
 *   else { assertNever(ref); }
 * }
 */
export function assertNever(x: never, message?: string): never {
  throw new Error(message ?? `[Refast] Unhandled case: ${JSON.stringify(x)}`);
}

export * from './sizes';

