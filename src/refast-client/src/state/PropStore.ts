/**
 * PropStore - Frontend-only state for storing component prop values.
 * 
 * This store allows values from component events (like input changes) to be
 * captured on the frontend and made available to subsequent callbacks without
 * requiring server roundtrips for each state update.
 * 
 * Usage Pattern:
 * 1. Components use `ctx.save_prop("key")` to store event values on the frontend
 * 2. When a callback with `props=[...]` is invoked, matching prop store values
 *    are sent as keyword arguments to the Python callback
 * 
 * Example (Python):
 * ```python
 * Input(
 *     name="email",
 *     on_change=ctx.save_prop("email"),  # Store-only, no server call
 * )
 * 
 * Button(
 *     "Submit",
 *     on_click=ctx.callback(handle_submit, props=["email"]),  # email passed as kwarg
 * )
 * ```
 */

/**
 * Minimal interface for the prop store, exposed for dependency injection
 * in tests and alternative implementations.
 */
export interface PropStoreInterface {
  get(key: string): unknown;
  set(key: string, value: unknown): void;
  keys(): string[];
}

type PropStoreListener = (key: string, value: unknown) => void;

const FORBIDDEN_KEYS: ReadonlySet<string> = new Set([
  '__proto__',
  'constructor',
  'prototype',
]);

export class PropStore implements PropStoreInterface {
  private store: Map<string, unknown> = new Map();
  private listeners: Set<PropStoreListener> = new Set();

  /**
   * Set a value in the prop store.
   */
  set(key: string, value: unknown): void {
    if (FORBIDDEN_KEYS.has(key)) {
      console.warn(`[Refast] PropStore blocked forbidden key: ${key}`);
      return;
    }
    this.store.set(key, value);
    this.notifyListeners(key, value);
  }

  /**
   * Get a value from the prop store.
   */
  get(key: string): unknown {
    if (FORBIDDEN_KEYS.has(key)) {
      return undefined;
    }
    const value = this.store.get(key);
    return value;
  }

  /**
   * Check if a key exists in the prop store.
   */
  has(key: string): boolean {
    if (FORBIDDEN_KEYS.has(key)) {
      return false;
    }
    return this.store.has(key);
  }

  /**
   * Delete a key from the prop store.
   */
  delete(key: string): void {
    if (FORBIDDEN_KEYS.has(key)) {
      return;
    }
    this.store.delete(key);
    this.notifyListeners(key, undefined);
  }

  /**
   * Clear all values from the prop store and notify listeners for each cleared key.
   */
  clear(): void {
    const existingKeys = Array.from(this.store.keys());
    this.store.clear();
    for (const key of existingKeys) {
      this.notifyListeners(key, undefined);
    }
  }

  /**
   * Get all values as a plain object.
   * This is sent to the backend with callback invocations.
   */
  getAll(): Record<string, unknown> {
    const result: Record<string, unknown> = {};
    this.store.forEach((value, key) => {
      if (!FORBIDDEN_KEYS.has(key)) {
        result[key] = value;
      }
    });
    return result;
  }

  /**
   * Get all keys in the prop store.
   * Used for regex pattern matching.
   */
  keys(): string[] {
    return Array.from(this.store.keys());
  }

  /**
   * Subscribe to prop store changes.
   */
  subscribe(listener: PropStoreListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private notifyListeners(key: string, value: unknown): void {
    this.listeners.forEach((listener) => listener(key, value));
  }
}

// Global singleton instance
export const propStore = new PropStore();
