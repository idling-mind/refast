import React, { createContext, useContext, useCallback, useMemo, useRef, useEffect } from 'react';
import { EventMessage, UpdateMessage, ComponentTree, ThemePayload } from '../types';
import { persistentStateManager } from '../state/PersistentStateManager';
import { refastJsHelper } from '../utils/refastJsHelper';
import { refastBus } from '../utils/eventBus';
import {
  createSingleActionExecutor,
  invokeSafeBoundMethod,
  registerBoundMethods,
  SAFE_NATIVE_DOM_METHODS,
} from '../utils/actionExecutor';

export { invokeSafeBoundMethod, registerBoundMethods, SAFE_NATIVE_DOM_METHODS as SAFE_DOM_METHODS };

const MAX_OUTGOING_QUEUE_SIZE = 50;

function isDebugEnabled(): boolean {
  return typeof window !== 'undefined' && window.__REFAST_DEBUG__ === true;
}

// ---------------------------------------------------------------------------
// CRIT-07: Hardened runtime theme stylesheet updates
// ---------------------------------------------------------------------------

const CSS_VAR_NAME_RE = /^--[a-zA-Z0-9-]+$/;
// eslint-disable-next-line no-control-regex
const UNSAFE_CSS_VALUE_RE = /[{};<>]|\/\*|\*\/|url\s*\(|@import|expression\s*\(|[\u0000-\u001F\u007F]/i;

/**
 * Validate a CSS custom property key against `/^--[a-zA-Z0-9-]+$/`.
 */
export function isValidCssVarName(key: string): boolean {
  return typeof key === 'string' && CSS_VAR_NAME_RE.test(key);
}

/**
 * Validate a CSS declaration value against injection characters/tokens
 * (`{`, `}`, `;`, `<`, `>`, `/*`, `*\/`, `url(`, `@import`, `expression(`, control chars).
 */
export function isValidCssValue(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 512) return false;
  return !UNSAFE_CSS_VALUE_RE.test(trimmed);
}

/**
 * CSS variable names that may be set as inline styles by a previous
 * (buggy) version of this function. We clean them up on the first call.
 */
let _inlineStylesCleaned = false;

/**
 * Apply a runtime theme update using stylesheet rules (not inline styles).
 *
 * Validates all CSS custom property names and values against CSS injection,
 * applies CSP nonce from `<meta name="csp-nonce">` when present, mirrors
 * `--radius` into both `:root` and `.dark`, and honors `defaultMode`.
 */
export function applyThemeUpdate(theme: ThemePayload): void {
  const root = document.documentElement;

  // --- Housekeeping: remove any inline style overrides left from an
  //     earlier (incorrect) implementation that used root.style.setProperty.
  if (!_inlineStylesCleaned) {
    const inlineStyle = root.style;
    const toRemove: string[] = [];
    for (let i = 0; i < inlineStyle.length; i++) {
      const prop = inlineStyle[i];
      if (prop.startsWith('--')) {
        toRemove.push(prop);
      }
    }
    toRemove.forEach((p) => inlineStyle.removeProperty(p));
    _inlineStylesCleaned = true;
  }

  // --- Blank the server-rendered theme block so stale values don't persist.
  const serverBlock = document.querySelector('style[data-refast-theme]');
  if (serverBlock) {
    (serverBlock as HTMLStyleElement).textContent = '';
  }

  // --- Build the runtime stylesheet with both :root and .dark blocks.
  let sheet = document.querySelector('style[data-refast-theme-runtime]') as HTMLStyleElement | null;
  if (!sheet) {
    sheet = document.createElement('style');
    sheet.setAttribute('data-refast-theme-runtime', '');
    document.head.appendChild(sheet);
  }

  // Apply CSP nonce if server provided <meta name="csp-nonce" content="...">
  const nonceMeta = document.querySelector('meta[name="csp-nonce"]');
  const cspNonce = nonceMeta?.getAttribute('content');
  if (cspNonce) {
    sheet.setAttribute('nonce', cspNonce);
  }

  const filterEntries = (record: Record<string, string> | undefined): [string, string][] => {
    if (!record || typeof record !== 'object') return [];
    const safe: [string, string][] = [];
    for (const [k, v] of Object.entries(record)) {
      if (!isValidCssVarName(k)) {
        console.warn(`[Refast] Ignoring invalid theme CSS variable name: ${k}`);
        continue;
      }
      if (!isValidCssValue(v)) {
        console.warn(`[Refast] Ignoring unsafe theme CSS value for ${k}`);
        continue;
      }
      safe.push([k, v.trim()]);
    }
    return safe;
  };

  const lightEntries = filterEntries(theme.light);
  const darkEntries = filterEntries(theme.dark);

  // Include validated --radius in BOTH :root and .dark blocks
  if (theme.radius) {
    if (isValidCssValue(theme.radius)) {
      const safeRadius = theme.radius.trim();
      lightEntries.push(['--radius', safeRadius]);
      darkEntries.push(['--radius', safeRadius]);
    } else {
      console.warn('[Refast] Ignoring unsafe theme radius value');
    }
  }

  const lightLines = lightEntries.map(([k, v]) => `  ${k}: ${v};`).join('\n');
  const darkLines = darkEntries.map(([k, v]) => `  ${k}: ${v};`).join('\n');

  let css = '';
  if (lightLines) css += `:root {\n${lightLines}\n}\n`;
  if (darkLines) css += `.dark {\n${darkLines}\n}`;

  sheet.textContent = css;

  // --- Font family (validated before applying to body.style)
  if (theme.fontFamily) {
    if (isValidCssValue(theme.fontFamily)) {
      document.body.style.fontFamily = theme.fontFamily.trim();
    } else {
      console.warn('[Refast] Ignoring unsafe theme fontFamily value');
    }
  } else {
    document.body.style.removeProperty('font-family');
  }

  // --- Honor defaultMode if provided
  if (theme.defaultMode === 'dark') {
    root.classList.add('dark');
    root.classList.remove('light');
  } else if (theme.defaultMode === 'light') {
    root.classList.remove('dark');
    root.classList.add('light');
  } else if (theme.defaultMode === 'system') {
    const prefersDark =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-color-scheme: dark)').matches;
    if (prefersDark) {
      root.classList.add('dark');
      root.classList.remove('light');
    } else {
      root.classList.remove('dark');
      root.classList.add('light');
    }
  }
}

// ---------------------------------------------------------------------------
// EventManager Context & Provider
// ---------------------------------------------------------------------------

interface EventManagerContextValue {
  invokeCallback: (
    callbackId: string,
    data: Record<string, unknown>,
    eventData?: Record<string, unknown>
  ) => void;
  emitEvent: (eventType: string, data: unknown) => void;
  subscribe: (channel: string) => void;
  unsubscribe: (channel: string) => void;
  onUpdate: (handler: (message: UpdateMessage) => void) => () => void;
  /**
   * Register a handler for a specific WebSocket message type.
   * Built-in types (js_exec, bound_method_call, theme_update, etc.) already
   * have default handlers; additional handlers are additive.
   * Returns an unsubscribe function for cleanup.
   */
  registerMessageHandler: (
    type: UpdateMessage['type'],
    handler: (msg: UpdateMessage) => void
  ) => () => void;
  websocket: WebSocket | null;
}

const EventManagerContext = createContext<EventManagerContextValue | null>(null);

interface EventManagerProviderProps {
  children: React.ReactNode;
  websocket: WebSocket | null;
  /**
   * Optional pre-parsed message subscription from `useWebSocket` to avoid
   * duplicate `JSON.parse` calls per incoming frame.
   */
  subscribeMessage?: (handler: (msg: unknown) => void) => () => void;
  onComponentUpdate?: (id: string, component: ComponentTree | null, operation?: string) => void;
}

/**
 * Provides event management to the component tree.
 */
export function EventManagerProvider({
  children,
  websocket,
  subscribeMessage,
  onComponentUpdate: _onComponentUpdate,
}: EventManagerProviderProps): React.ReactElement<any> {
  const updateHandlers = useRef<Set<(message: UpdateMessage) => void>>(new Set());
  const websocketRef = useRef<WebSocket | null>(websocket);
  const messageHandlerRegistry = useRef<Map<string, Set<(msg: UpdateMessage) => void>>>(new Map());
  const outgoingQueueRef = useRef<string[]>([]);

  const flushOutgoingQueue = useCallback((ws: WebSocket) => {
    if (outgoingQueueRef.current.length === 0) return;
    const queued = outgoingQueueRef.current.splice(0, outgoingQueueRef.current.length);
    for (let i = 0; i < queued.length; i++) {
      if (ws.readyState !== WebSocket.OPEN) {
        outgoingQueueRef.current.unshift(...queued.slice(i));
        break;
      }
      try {
        ws.send(queued[i]);
      } catch (error) {
        console.error('[Refast] Failed to flush queued EventManager message:', error);
      }
    }
  }, []);

  const sendOrQueue = useCallback((payload: unknown): void => {
    const serialized = JSON.stringify(payload);
    const ws = websocketRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(serialized);
      return;
    }

    // Queue up to MAX_OUTGOING_QUEUE_SIZE messages during brief reconnects
    if (outgoingQueueRef.current.length >= MAX_OUTGOING_QUEUE_SIZE) {
      outgoingQueueRef.current.shift();
    }
    outgoingQueueRef.current.push(serialized);
  }, []);

  // Keep websocket ref updated and flush queued messages when socket opens
  useEffect(() => {
    websocketRef.current = websocket;
    if (!websocket) return;

    if (websocket.readyState === WebSocket.OPEN) {
      flushOutgoingQueue(websocket);
      return;
    }

    const handleOpen = () => {
      flushOutgoingQueue(websocket);
    };
    websocket.addEventListener('open', handleOpen, { once: true });
    return () => {
      websocket.removeEventListener('open', handleOpen);
    };
  }, [websocket, flushOutgoingQueue]);

  // Stable handler registration — operates on a ref so it never causes re-renders.
  const registerMessageHandler = useCallback(
    (type: UpdateMessage['type'], handler: (msg: UpdateMessage) => void): (() => void) => {
      const registry = messageHandlerRegistry.current;
      if (!registry.has(type)) registry.set(type, new Set());
      registry.get(type)!.add(handler);
      return () => registry.get(type)?.delete(handler);
    },
    []
  );

  const invokeCallback = useCallback(
    (callbackId: string, data: Record<string, unknown>, eventData?: Record<string, unknown>) => {
      // Send bound args + props as 'data' (becomes **kwargs on the backend)
      // Send DOM event data separately as 'eventData' (accessible via ctx.event_data)
      const message: EventMessage = {
        type: 'callback',
        callbackId,
        data,
        ...(eventData && Object.keys(eventData).length > 0 ? { eventData } : {}),
      };

      sendOrQueue(message);
    },
    [sendOrQueue]
  );

  const invokeCallbackRef = useRef(invokeCallback);
  useEffect(() => {
    invokeCallbackRef.current = invokeCallback;
  }, [invokeCallback]);

  // Register built-in message handlers.
  useEffect(() => {
    const unregister: (() => void)[] = [];

    unregister.push(
      registerMessageHandler('store_update', (msg) => {
        if (msg.updates) persistentStateManager.handleUpdates(msg.updates);
      })
    );

    unregister.push(
      registerMessageHandler('store_ready', () => {
        persistentStateManager.handleStoreReady();
      })
    );

    unregister.push(
      registerMessageHandler('js_exec', (msg) => {
        if (!msg.code) return;
        try {
          // eslint-disable-next-line no-new-func
          const fn = new Function('args', 'refast', msg.code);
          fn(msg.args || {}, refastJsHelper);
        } catch (error) {
          console.error('[Refast] Error executing JavaScript from server:', error);
          console.error('[Refast] Code:', msg.code);
          if (isDebugEnabled()) {
            refastBus.emit('refast:debug-error', {
              type: 'Server JavaScript Execution Exception',
              message: error instanceof Error ? error.message : String(error),
              timestamp: Date.now(),
              details: { code: msg.code, stack: error instanceof Error ? error.stack : undefined },
            });
          }
        }
      })
    );

    unregister.push(
      registerMessageHandler('bound_method_call', (msg) => {
        if (!msg.targetId || !msg.methodName) return;
        const positionalArgs = (Array.isArray(msg.args) ? msg.args : []) as unknown[];
        const kwargs = msg.kwargs || {};
        invokeSafeBoundMethod(msg.targetId, msg.methodName, positionalArgs, kwargs);
      })
    );

    unregister.push(
      registerMessageHandler('resync_store', () => {
        persistentStateManager.resyncStore();
      })
    );

    unregister.push(
      registerMessageHandler('theme_update', (msg) => {
        if (msg.theme) applyThemeUpdate(msg.theme);
      })
    );

    unregister.push(
      registerMessageHandler('desktop_notification', (msg) => {
        const title = msg.title || '';
        const body = msg.body;
        const icon = msg.icon;
        const tag = msg.tag;
        const silent = msg.silent;
        const requireInteraction = msg.require_interaction;
        const onClickRef = msg.on_click;
        const onCloseRef = msg.on_close;
        const onPermissionGrantedRef = msg.on_permission_granted;
        const onPermissionDeniedRef = msg.on_permission_denied;

        const currentInvokeCallback = (
          callbackId: string,
          data: Record<string, unknown>,
          eventData?: Record<string, unknown>
        ) => invokeCallbackRef.current(callbackId, data, eventData);

        const invokeHelper = (
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          ref: any,
          eventData: Record<string, unknown> = {},
          args: unknown[] = []
        ) => {
          if (ref) {
            const executor = createSingleActionExecutor(ref, {
              invokeCallback: currentInvokeCallback,
            });
            void executor(eventData, args);
          }
        };

        if (!('Notification' in window)) {
          console.warn('[Refast] Desktop notifications are not supported in this browser.');
          invokeHelper(onPermissionDeniedRef);
          return;
        }

        const showNotification = () => {
          const options: NotificationOptions = {
            body,
            icon,
            tag,
            silent,
            requireInteraction,
          };
          try {
            const notification = new Notification(title, options);

            notification.onclick = (e) => {
              window.focus();
              invokeHelper(onClickRef, {}, [e]);
            };

            if (onCloseRef) {
              notification.onclose = (e) => {
                invokeHelper(onCloseRef, {}, [e]);
              };
            }
          } catch (err) {
            console.error('[Refast] Failed to trigger native desktop notification:', err);
          }
        };

        if (Notification.permission === 'granted') {
          invokeHelper(onPermissionGrantedRef);
          showNotification();
        } else if (Notification.permission === 'denied') {
          console.warn('[Refast] Desktop notification permission is denied.');
          invokeHelper(onPermissionDeniedRef);
        } else {
          Notification.requestPermission().then((permission) => {
            if (permission === 'granted') {
              invokeHelper(onPermissionGrantedRef);
              showNotification();
            } else {
              console.warn('[Refast] Desktop notification permission request was denied.');
              invokeHelper(onPermissionDeniedRef);
            }
          });
        }
      })
    );

    unregister.push(
      registerMessageHandler('debug_event', (msg) => {
        if (msg.event && isDebugEnabled()) {
          refastBus.emit('refast:debug-error', {
            type: msg.event.type,
            message: msg.event.message,
            timestamp: Date.now(),
            details: msg.event.details,
          });
        }
      })
    );

    unregister.push(
      registerMessageHandler('validation_error', (msg) => {
        if (isDebugEnabled()) {
          refastBus.emit('refast:debug-error', {
            type: 'Backend Validation Error',
            message: 'WebSocket message validation failed on the backend.',
            timestamp: Date.now(),
            details: msg.details,
          });
        }
      })
    );

    return () => unregister.forEach((f) => f());
  }, [registerMessageHandler]);

  // Listen for refast:callback and refast:custom-event events dispatched by refastJsHelper / ConnectionStatus.
  useEffect(() => {
    const unsubCallback = refastBus.on('refast:callback', ({ callbackId, data }) => {
      sendOrQueue({ type: 'callback', callbackId, data });
    });

    const unsubEvent = refastBus.on('refast:custom-event', ({ eventType, data }) => {
      sendOrQueue({ type: 'event', eventType, data });
    });

    return () => {
      unsubCallback();
      unsubEvent();
    };
  }, [sendOrQueue]);

  // Dispatch an already-parsed message to all update handlers and registered type handlers
  // with isolated try/catch per handler so one failing handler never breaks others or gets
  // misreported as a JSON parse error.
  const dispatchParsedMessage = useCallback((rawMessage: unknown) => {
    if (!rawMessage || typeof rawMessage !== 'object') return;
    const message = rawMessage as UpdateMessage;

    if (message.type === 'pong') return;

    updateHandlers.current.forEach((handler) => {
      try {
        handler(message);
      } catch (error) {
        console.error('[Refast] Error in update handler:', error);
      }
    });

    messageHandlerRegistry.current.get(message.type)?.forEach((handler) => {
      try {
        handler(message);
      } catch (error) {
        console.error(`[Refast] Error in message handler for '${message.type}':`, error);
      }
    });
  }, []);

  // Subscribe to incoming messages — prefer pre-parsed stream from useWebSocket (1x JSON.parse total),
  // falling back to direct WebSocket listener when EventManagerProvider is mounted standalone.
  useEffect(() => {
    if (subscribeMessage) {
      return subscribeMessage(dispatchParsedMessage);
    }

    if (!websocket) return;

    const handleMessage = (event: MessageEvent) => {
      let message: unknown;
      try {
        message = JSON.parse(event.data);
      } catch (error) {
        console.error('[Refast] Error parsing WebSocket message:', error);
        return;
      }

      dispatchParsedMessage(message);
    };

    websocket.addEventListener('message', handleMessage);
    return () => websocket.removeEventListener('message', handleMessage);
  }, [subscribeMessage, websocket, dispatchParsedMessage]);

  const emitEvent = useCallback(
    (eventType: string, data: unknown) => {
      const message: EventMessage = {
        type: 'event',
        eventType,
        data: data as Record<string, unknown>,
      };

      sendOrQueue(message);
    },
    [sendOrQueue]
  );

  const subscribe = useCallback(
    (channel: string) => {
      const message: EventMessage = {
        type: 'subscribe',
        eventType: channel,
      };

      sendOrQueue(message);
    },
    [sendOrQueue]
  );

  const unsubscribe = useCallback(
    (channel: string) => {
      const message: EventMessage = {
        type: 'unsubscribe',
        eventType: channel,
      };

      sendOrQueue(message);
    },
    [sendOrQueue]
  );

  const onUpdate = useCallback((handler: (message: UpdateMessage) => void) => {
    updateHandlers.current.add(handler);
    return () => {
      updateHandlers.current.delete(handler);
    };
  }, []);

  const value = useMemo(
    () => ({
      invokeCallback,
      emitEvent,
      subscribe,
      unsubscribe,
      onUpdate,
      registerMessageHandler,
      websocket,
    }),
    [invokeCallback, emitEvent, subscribe, unsubscribe, onUpdate, registerMessageHandler, websocket]
  );

  return <EventManagerContext.Provider value={value}>{children}</EventManagerContext.Provider>;
}

/**
 * Hook to access the event manager.
 */
export function useEventManager(): EventManagerContextValue {
  const context = useContext(EventManagerContext);

  if (!context) {
    throw new Error('useEventManager must be used within EventManagerProvider');
  }

  return context;
}

/**
 * Hook to listen for specific event types.
 */
export function useEvent(eventType: string, handler: (data: unknown) => void): void {
  const { onUpdate } = useEventManager();

  useEffect(() => {
    return onUpdate((message) => {
      if (message.type === 'event' && message.eventType === eventType) {
        handler(message.data);
      }
    });
  }, [eventType, handler, onUpdate]);
}

/**
 * Hook to subscribe to a channel on mount.
 */
export function useChannel(channel: string): void {
  const { subscribe, unsubscribe } = useEventManager();

  useEffect(() => {
    subscribe(channel);
    return () => unsubscribe(channel);
  }, [channel, subscribe, unsubscribe]);
}
