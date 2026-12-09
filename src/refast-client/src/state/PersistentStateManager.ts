/**
 * Persistent state manager for browser storage (localStorage and sessionStorage).
 *
 * Handles syncing between Python backend and browser storage, providing
 * persistent state that survives page refreshes and browser restarts.
 */

const STORAGE_PREFIX = 'refast:';
const LOCAL_PREFIX = `${STORAGE_PREFIX}local:`;
const SESSION_PREFIX = `${STORAGE_PREFIX}session:`;
const FORBIDDEN_KEYS: ReadonlySet<string> = new Set([
  '__proto__',
  'constructor',
  'prototype',
]);

/**
 * Store update operation from the backend.
 */
export interface StoreUpdate {
  storageType: 'local' | 'session';
  operation: 'set' | 'delete' | 'clear';
  key: string | null;
  value?: unknown;
  encrypt?: boolean;
}

/**
 * Store data structure sent to backend on init.
 */
export interface StoreData {
  local: Record<string, string>;
  session: Record<string, string>;
}

/**
 * Safely access a native browser Web Storage object (`localStorage` or `sessionStorage`).
 * Returns `null` in sandboxed iframes, restricted privacy modes (`SecurityError`),
 * or non-browser environments rather than throwing and bricking app boot.
 */
function tryGetNativeStorage(storageType: 'local' | 'session'): Storage | null {
  try {
    if (typeof window === 'undefined') {
      return null;
    }
    const storage = storageType === 'local' ? window.localStorage : window.sessionStorage;
    return storage ?? null;
  } catch {
    return null;
  }
}

function getPrefix(storageType: 'local' | 'session'): string {
  return storageType === 'local' ? LOCAL_PREFIX : SESSION_PREFIX;
}

/**
 * Safely collect all Refast-prefixed keys from native Web Storage.
 */
function getNativeRefastKeys(storage: Storage, prefix: string): string[] {
  const keys: string[] = [];
  try {
    const len = storage.length;
    for (let i = 0; i < len; i++) {
      try {
        const key = storage.key(i);
        if (key && key.startsWith(prefix)) {
          keys.push(key);
        }
      } catch {
        // Ignore per-key access errors
      }
    }
  } catch {
    // Ignore storage length/enumeration errors
  }
  return keys;
}

/**
 * PersistentStateManager handles syncing browser storage with the backend.
 *
 * All Web Storage operations are guarded with try/catch and transparently
 * fall back to an in-memory Map when `localStorage` or `sessionStorage` is
 * unavailable (e.g., sandboxed iframes, private browsing `SecurityError`, or
 * `QuotaExceededError`).
 */
export class PersistentStateManager {
  private websocket: WebSocket | null = null;
  private initialized = false;
  private onReadyCallback: (() => void) | null = null;
  private memoryFallback: Record<'local' | 'session', Map<string, string>> = {
    local: new Map(),
    session: new Map(),
  };

  /**
   * Read all Refast-prefixed entries from native storage + in-memory fallback.
   */
  private readStorage(storageType: 'local' | 'session'): Record<string, string> {
    const prefix = getPrefix(storageType);
    const data: Record<string, string> = {};
    const nativeStorage = tryGetNativeStorage(storageType);

    if (nativeStorage) {
      const keys = getNativeRefastKeys(nativeStorage, prefix);
      for (const fullKey of keys) {
        const key = fullKey.substring(prefix.length);
        if (FORBIDDEN_KEYS.has(key)) continue;
        try {
          const value = nativeStorage.getItem(fullKey);
          if (value !== null) {
            data[key] = value;
          }
        } catch {
          // Ignore individual getItem failure
        }
      }
    }

    // Overlay in-memory fallback entries (e.g. written after QuotaExceededError or SecurityError)
    this.memoryFallback[storageType].forEach((value, fullKey) => {
      if (fullKey.startsWith(prefix)) {
        const key = fullKey.substring(prefix.length);
        if (!FORBIDDEN_KEYS.has(key)) {
          data[key] = value;
        }
      }
    });

    return data;
  }

  /**
   * Safely write a key to native storage, falling back to in-memory Map on error.
   */
  private safeSetItem(storageType: 'local' | 'session', fullKey: string, value: string): void {
    const nativeStorage = tryGetNativeStorage(storageType);
    if (nativeStorage) {
      try {
        nativeStorage.setItem(fullKey, value);
        // Native succeeded; remove any stale fallback entry for this key
        this.memoryFallback[storageType].delete(fullKey);
        return;
      } catch (error) {
        console.warn(`[Refast] Failed to write to ${storageType}Storage; using in-memory fallback:`, error);
      }
    }
    this.memoryFallback[storageType].set(fullKey, value);
  }

  /**
   * Safely read a key from in-memory fallback or native storage.
   */
  private safeGetItem(storageType: 'local' | 'session', fullKey: string): string | null {
    const fallback = this.memoryFallback[storageType];
    if (fallback.has(fullKey)) {
      return fallback.get(fullKey) ?? null;
    }
    const nativeStorage = tryGetNativeStorage(storageType);
    if (nativeStorage) {
      try {
        return nativeStorage.getItem(fullKey);
      } catch {
        return null;
      }
    }
    return null;
  }

  /**
   * Safely remove a key from both in-memory fallback and native storage.
   */
  private safeRemoveItem(storageType: 'local' | 'session', fullKey: string): void {
    this.memoryFallback[storageType].delete(fullKey);
    const nativeStorage = tryGetNativeStorage(storageType);
    if (nativeStorage) {
      try {
        nativeStorage.removeItem(fullKey);
      } catch {
        // Ignore removal failures in restricted storage contexts
      }
    }
  }

  /**
   * Safely clear all Refast-prefixed keys from both in-memory fallback and native storage.
   */
  private safeClearPrefixed(storageType: 'local' | 'session'): void {
    const prefix = getPrefix(storageType);
    const fallback = this.memoryFallback[storageType];
    for (const fullKey of Array.from(fallback.keys())) {
      if (fullKey.startsWith(prefix)) {
        fallback.delete(fullKey);
      }
    }

    const nativeStorage = tryGetNativeStorage(storageType);
    if (nativeStorage) {
      const keys = getNativeRefastKeys(nativeStorage, prefix);
      for (const fullKey of keys) {
        try {
          nativeStorage.removeItem(fullKey);
        } catch {
          // Ignore individual removeItem errors
        }
      }
    }
  }

  /**
   * Set the WebSocket connection to use for communication.
   */
  setWebSocket(ws: WebSocket | null): void {
    this.websocket = ws;

    if (ws && ws.readyState === WebSocket.OPEN) {
      this.sendInitialState();
    } else if (ws) {
      // Wait for connection to open
      ws.addEventListener('open', () => {
        this.sendInitialState();
      }, { once: true });
    }
  }

  /**
   * Register a callback to be called when store is ready (after init is acknowledged).
   */
  onReady(callback: () => void): void {
    this.onReadyCallback = callback;
  }

  /**
   * Called when backend acknowledges store_init.
   */
  handleStoreReady(): void {
    if (this.onReadyCallback) {
      this.onReadyCallback();
    }
  }

  /**
   * Check if store has been initialized with backend.
   */
  isInitialized(): boolean {
    return this.initialized;
  }

  /**
   * Resync the store state with the backend.
   * This sends the current browser storage state as a store_sync message.
   */
  resyncStore(): void {
    if (!this.websocket || this.websocket.readyState !== WebSocket.OPEN) {
      console.warn('[Refast] Cannot resync store: WebSocket not connected');
      return;
    }

    const data: StoreData = {
      local: this.readStorage('local'),
      session: this.readStorage('session'),
    };

    try {
      this.websocket.send(JSON.stringify({
        type: 'store_sync',
        data,
      }));
    } catch (error) {
      console.error('[Refast] Failed to send store_sync:', error);
    }
  }

  /**
   * Send the current browser storage state to the backend.
   */
  sendInitialState(): void {
    if (!this.websocket || this.websocket.readyState !== WebSocket.OPEN) {
      return;
    }

    if (this.initialized) {
      return;
    }

    const data: StoreData = {
      local: this.readStorage('local'),
      session: this.readStorage('session'),
    };

    const path =
      typeof window !== 'undefined' && window.location
        ? window.location.pathname + window.location.search
        : '/';

    try {
      // Include current path (with query string) so backend renders the correct page
      this.websocket.send(JSON.stringify({
        type: 'store_init',
        data,
        path,
      }));
      this.initialized = true;
    } catch (error) {
      console.error('[Refast] Failed to send store_init:', error);
    }
  }

  /**
   * Handle store updates from the backend.
   */
  handleUpdates(updates: StoreUpdate[]): void {
    for (const update of updates) {
      this.applyUpdate(update);
    }
  }

  /**
   * Apply a single store update.
   */
  private applyUpdate(update: StoreUpdate): void {
    const prefix = getPrefix(update.storageType);

    switch (update.operation) {
      case 'set':
        if (update.key !== null && update.value !== undefined) {
          if (FORBIDDEN_KEYS.has(update.key)) {
            console.warn(`[Refast] PersistentStateManager blocked forbidden key: ${update.key}`);
            return;
          }
          // Serialize the value for storage
          // Primitives are stored as-is, objects/arrays as JSON
          const value = update.value;
          const serialized = typeof value === 'string' ? value : JSON.stringify(value);
          this.safeSetItem(update.storageType, `${prefix}${update.key}`, serialized);
        }
        break;

      case 'delete':
        if (update.key !== null) {
          this.safeRemoveItem(update.storageType, `${prefix}${update.key}`);
        }
        break;

      case 'clear':
        // Only clear Refast-prefixed keys
        this.safeClearPrefixed(update.storageType);
        break;
    }
  }

  /**
   * Read a value from browser storage directly.
   * Useful for getting initial values before backend sync.
   */
  get(storageType: 'local' | 'session', key: string): string | null {
    if (FORBIDDEN_KEYS.has(key)) {
      return null;
    }
    const prefix = getPrefix(storageType);
    return this.safeGetItem(storageType, `${prefix}${key}`);
  }

  /**
   * Get all values from a storage type.
   */
  getAll(storageType: 'local' | 'session'): Record<string, string> {
    return this.readStorage(storageType);
  }

  /**
   * Reset the initialized state (used on reconnect).
   */
  reset(): void {
    this.initialized = false;
  }
}

// Singleton instance
export const persistentStateManager = new PersistentStateManager();
