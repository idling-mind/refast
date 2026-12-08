import { useEffect, useState, useRef, useCallback } from 'react';
import { WebSocketOptions, WebSocketState } from '../types';
import { refastBus } from '../utils/eventBus';

const DEFAULT_MAX_RECONNECT_DELAY = 30000;
const DEFAULT_HEARTBEAT_TIMEOUT = 10000;
const DEFAULT_MAX_QUEUE_SIZE = 50;

/**
 * Compute exponential backoff delay with equal random jitter:
 * `delay * (0.5 + Math.random() * 0.5)`, capped at `maxDelay`.
 */
export function computeBackoffDelay(
  baseInterval: number,
  attempt: number,
  maxDelay: number = DEFAULT_MAX_RECONNECT_DELAY
): number {
  const base = Math.min(baseInterval * Math.pow(2, attempt), maxDelay);
  return Math.round(base * (0.5 + Math.random() * 0.5));
}

function isDebugEnabled(): boolean {
  return typeof window !== 'undefined' && window.__REFAST_DEBUG__ === true;
}

/**
 * Wrap `socket.send` to emit outgoing frames to DebugPanel ONLY when debug mode
 * is strictly enabled (`window.__REFAST_DEBUG__ === true`).
 */
function attachDebugSendInterceptor(socket: WebSocket): void {
  if (!isDebugEnabled()) return;
  const originalSend = socket.send;
  socket.send = function (data: string | ArrayBufferLike | Blob | ArrayBufferView) {
    try {
      if (typeof data === 'string') {
        const parsed = JSON.parse(data);
        refastBus.emit('refast:debug-message', {
          direction: 'out',
          message: parsed,
          timestamp: Date.now(),
        });
      }
    } catch {
      // ignore debug parse errors
    }
    return originalSend.call(this, data);
  };
}

/**
 * WebSocket connection manager hook.
 */
export function useWebSocket(options: WebSocketOptions) {
  const {
    url,
    reconnect = true,
    reconnectInterval = 3000,
    maxReconnectAttempts = 5,
    heartbeatInterval = 0,
    heartbeatTimeout = DEFAULT_HEARTBEAT_TIMEOUT,
    maxQueueSize = DEFAULT_MAX_QUEUE_SIZE,
    onMessage,
    onOpen,
    onClose,
    onError,
  } = options;

  const [state, setState] = useState<WebSocketState>({
    socket: null,
    isConnected: false,
    isConnecting: false,
    reconnectAttempts: 0,
  });

  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const heartbeatIntervalRef = useRef<ReturnType<typeof setInterval> | undefined>(undefined);
  const heartbeatTimeoutRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const socketRef = useRef<WebSocket | null>(null);
  const reconnectAttemptsRef = useRef(0);
  const mountedRef = useRef(false);
  const connectingRef = useRef(false);
  const intentionalCloseRef = useRef(false);
  const outgoingQueueRef = useRef<string[]>([]);
  const messageSubscribersRef = useRef<Set<(msg: unknown) => void>>(new Set());

  // Use refs for callbacks to avoid re-creating connect function
  const onOpenRef = useRef(onOpen);
  const onCloseRef = useRef(onClose);
  const onErrorRef = useRef(onError);
  const onMessageRef = useRef(onMessage);

  useEffect(() => {
    onOpenRef.current = onOpen;
    onCloseRef.current = onClose;
    onErrorRef.current = onError;
    onMessageRef.current = onMessage;
  }, [onOpen, onClose, onError, onMessage]);

  const clearHeartbeatTimers = useCallback(() => {
    if (heartbeatIntervalRef.current !== undefined) {
      clearInterval(heartbeatIntervalRef.current);
      heartbeatIntervalRef.current = undefined;
    }
    if (heartbeatTimeoutRef.current !== undefined) {
      clearTimeout(heartbeatTimeoutRef.current);
      heartbeatTimeoutRef.current = undefined;
    }
  }, []);

  const clearHeartbeatTimeout = useCallback(() => {
    if (heartbeatTimeoutRef.current !== undefined) {
      clearTimeout(heartbeatTimeoutRef.current);
      heartbeatTimeoutRef.current = undefined;
    }
  }, []);

  const startHeartbeat = useCallback(
    (socket: WebSocket) => {
      clearHeartbeatTimers();
      if (!heartbeatInterval || heartbeatInterval <= 0) return;

      heartbeatIntervalRef.current = setInterval(() => {
        if (socketRef.current !== socket || socket.readyState !== WebSocket.OPEN) {
          clearHeartbeatTimers();
          return;
        }

        try {
          socket.send(JSON.stringify({ type: 'ping', ts: Date.now() }));
        } catch {
          // If send fails, close so reconnect logic runs
          try {
            socket.close();
          } catch {
            // ignore
          }
          return;
        }

        if (heartbeatTimeoutRef.current === undefined) {
          heartbeatTimeoutRef.current = setTimeout(() => {
            heartbeatTimeoutRef.current = undefined;
            if (socketRef.current === socket && socket.readyState === WebSocket.OPEN) {
              console.warn('[Refast] WebSocket heartbeat timed out; closing stale socket');
              socket.close();
            }
          }, heartbeatTimeout);
        }
      }, heartbeatInterval);
    },
    [clearHeartbeatTimers, heartbeatInterval, heartbeatTimeout]
  );

  const flushOutgoingQueue = useCallback((socket: WebSocket) => {
    if (outgoingQueueRef.current.length === 0) return;
    const queued = outgoingQueueRef.current.splice(0, outgoingQueueRef.current.length);
    for (let i = 0; i < queued.length; i++) {
      if (socket.readyState !== WebSocket.OPEN) {
        // Put unsent tail back at the front of the queue
        outgoingQueueRef.current.unshift(...queued.slice(i));
        break;
      }
      try {
        socket.send(queued[i]);
      } catch (error) {
        console.error('[Refast] Failed to flush queued WebSocket message:', error);
      }
    }
  }, []);

  const connect = useCallback(() => {
    // Don't connect if unmounted or already connecting/connected
    if (!mountedRef.current) return;
    if (connectingRef.current) return;
    if (socketRef.current?.readyState === WebSocket.OPEN) return;
    if (socketRef.current?.readyState === WebSocket.CONNECTING) return;

    intentionalCloseRef.current = false;

    if (reconnectTimeoutRef.current !== undefined) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = undefined;
    }

    // Clean up any stale previous connection without triggering reconnect
    if (socketRef.current) {
      const prev = socketRef.current;
      socketRef.current = null;
      prev.onopen = null;
      prev.onclose = null;
      prev.onerror = null;
      prev.onmessage = null;
      try {
        prev.close();
      } catch {
        // ignore
      }
    }

    connectingRef.current = true;
    setState((s) => ({ ...s, isConnecting: true }));

    try {
      const socket = new WebSocket(url);
      attachDebugSendInterceptor(socket);

      socketRef.current = socket;

      socket.onopen = () => {
        if (socketRef.current !== socket) return;
        connectingRef.current = false;
        if (!mountedRef.current || intentionalCloseRef.current) {
          socket.close();
          return;
        }
        reconnectAttemptsRef.current = 0;
        setState({
          socket,
          isConnected: true,
          isConnecting: false,
          reconnectAttempts: 0,
        });
        flushOutgoingQueue(socket);
        startHeartbeat(socket);
        onOpenRef.current?.();
      };

      socket.onmessage = (event: MessageEvent) => {
        if (socketRef.current !== socket) return;
        // Any incoming frame proves the socket is alive
        clearHeartbeatTimeout();

        let parsed: unknown;
        try {
          parsed = JSON.parse(event.data);
        } catch (error) {
          console.error('[Refast] Error parsing WebSocket message:', error);
          return;
        }

        if (isDebugEnabled()) {
          try {
            refastBus.emit('refast:debug-message', {
              direction: 'in',
              message: parsed,
              timestamp: Date.now(),
            });
          } catch (error) {
            console.error('[Refast] Error emitting debug message:', error);
          }
        }

        // Handle heartbeat pong internally without forwarding to app handlers
        if (
          parsed !== null &&
          typeof parsed === 'object' &&
          (parsed as Record<string, unknown>).type === 'pong'
        ) {
          return;
        }

        if (onMessageRef.current) {
          try {
            onMessageRef.current(parsed);
          } catch (error) {
            console.error('[Refast] Error in WebSocket onMessage handler:', error);
          }
        }

        messageSubscribersRef.current.forEach((handler) => {
          try {
            handler(parsed);
          } catch (error) {
            console.error('[Refast] Error in WebSocket message subscriber:', error);
          }
        });
      };

      socket.onclose = () => {
        if (socketRef.current !== socket) return;
        socketRef.current = null;
        connectingRef.current = false;
        clearHeartbeatTimers();

        if (!mountedRef.current) return;

        setState((s) => ({
          ...s,
          socket: null,
          isConnected: false,
          isConnecting: false,
        }));
        onCloseRef.current?.();

        // Never reconnect after an explicit disconnect()
        if (intentionalCloseRef.current) return;

        // Attempt reconnection with jittered exponential backoff
        if (reconnect && reconnectAttemptsRef.current < maxReconnectAttempts && mountedRef.current) {
          const backoff = computeBackoffDelay(reconnectInterval, reconnectAttemptsRef.current);
          reconnectTimeoutRef.current = setTimeout(() => {
            reconnectTimeoutRef.current = undefined;
            if (!mountedRef.current || intentionalCloseRef.current) return;
            reconnectAttemptsRef.current += 1;
            setState((s) => ({
              ...s,
              reconnectAttempts: reconnectAttemptsRef.current,
            }));
            connect();
          }, backoff);
        }
      };

      socket.onerror = (error) => {
        if (socketRef.current !== socket) return;
        onErrorRef.current?.(error);
      };
    } catch (error) {
      connectingRef.current = false;
      setState((s) => ({
        ...s,
        isConnecting: false,
      }));
      console.error('WebSocket connection error:', error);
    }
  }, [
    url,
    reconnect,
    reconnectInterval,
    maxReconnectAttempts,
    clearHeartbeatTimers,
    clearHeartbeatTimeout,
    flushOutgoingQueue,
    startHeartbeat,
  ]);

  const disconnect = useCallback(() => {
    intentionalCloseRef.current = true;
    clearHeartbeatTimers();

    if (reconnectTimeoutRef.current !== undefined) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = undefined;
    }

    if (socketRef.current) {
      const socket = socketRef.current;
      socketRef.current = null;
      socket.onopen = null;
      socket.onclose = null;
      socket.onerror = null;
      socket.onmessage = null;
      try {
        socket.close();
      } catch {
        // ignore
      }
    }

    outgoingQueueRef.current = [];
    connectingRef.current = false;
    reconnectAttemptsRef.current = 0;
    setState({
      socket: null,
      isConnected: false,
      isConnecting: false,
      reconnectAttempts: 0,
    });
  }, [clearHeartbeatTimers]);

  const send = useCallback(
    (data: unknown): boolean => {
      const serialized = JSON.stringify(data);
      if (socketRef.current?.readyState === WebSocket.OPEN) {
        socketRef.current.send(serialized);
        return true;
      }

      if (!intentionalCloseRef.current && maxQueueSize > 0) {
        if (outgoingQueueRef.current.length >= maxQueueSize) {
          outgoingQueueRef.current.shift();
        }
        outgoingQueueRef.current.push(serialized);
      }
      return false;
    },
    [maxQueueSize]
  );

  const subscribeMessage = useCallback((handler: (msg: unknown) => void): (() => void) => {
    messageSubscribersRef.current.add(handler);
    return () => {
      messageSubscribersRef.current.delete(handler);
    };
  }, []);

  // Recover connection on browser 'online' and tab 'visibilitychange' events
  useEffect(() => {
    if (typeof window === 'undefined' || !reconnect) return;

    const triggerRecovery = () => {
      if (!mountedRef.current || intentionalCloseRef.current) return;
      const readyState = socketRef.current?.readyState;
      if (readyState === WebSocket.OPEN || readyState === WebSocket.CONNECTING) {
        return;
      }
      if (reconnectTimeoutRef.current !== undefined) {
        clearTimeout(reconnectTimeoutRef.current);
        reconnectTimeoutRef.current = undefined;
      }
      reconnectAttemptsRef.current = 0;
      setState((s) => ({ ...s, reconnectAttempts: 0 }));
      connect();
    };

    const handleOnline = () => {
      triggerRecovery();
    };

    const handleVisibilityChange = () => {
      if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
        triggerRecovery();
      }
    };

    window.addEventListener('online', handleOnline);
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange);
    }

    return () => {
      window.removeEventListener('online', handleOnline);
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', handleVisibilityChange);
      }
    };
  }, [reconnect, connect]);

  // Connect on mount - only re-run when URL changes
  useEffect(() => {
    mountedRef.current = true;
    intentionalCloseRef.current = false;

    // Small delay to handle React StrictMode double-mounting
    const timeoutId = setTimeout(() => {
      if (mountedRef.current && !intentionalCloseRef.current) {
        connect();
      }
    }, 100);

    return () => {
      mountedRef.current = false;
      clearTimeout(timeoutId);
      disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url]);

  return {
    socket: state.socket,
    isConnected: state.isConnected,
    isConnecting: state.isConnecting,
    reconnectAttempts: state.reconnectAttempts,
    connect,
    disconnect,
    send,
    subscribeMessage,
  };
}

/**
 * Build WebSocket URL from current location.
 */
export function buildWebSocketUrl(path: string = '/ws'): string {
  if (typeof window === 'undefined') {
    return `ws://localhost${path}`;
  }

  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}${path}`;
}

/**
 * Standalone WebSocket client class for non-hook usage.
 */
export class WebSocketClient {
  private socket: WebSocket | null = null;
  private url: string;
  private reconnect: boolean;
  private reconnectInterval: number;
  private maxReconnectAttempts: number;
  private heartbeatInterval: number;
  private heartbeatTimeout: number;
  private maxQueueSize: number;
  private reconnectAttempts: number = 0;
  private manualDisconnect: boolean = false;
  private reconnectTimeout: ReturnType<typeof setTimeout> | null = null;
  private heartbeatIntervalId: ReturnType<typeof setInterval> | null = null;
  private heartbeatTimeoutId: ReturnType<typeof setTimeout> | null = null;
  private outgoingQueue: string[] = [];
  private messageHandlers: Set<(data: unknown) => void> = new Set();
  private connectionHandlers: Set<(connected: boolean) => void> = new Set();
  private boundOnlineHandler: (() => void) | null = null;
  private boundVisibilityHandler: (() => void) | null = null;

  constructor(options: WebSocketOptions) {
    this.url = options.url;
    this.reconnect = options.reconnect ?? true;
    this.reconnectInterval = options.reconnectInterval ?? 3000;
    this.maxReconnectAttempts = options.maxReconnectAttempts ?? 10;
    this.heartbeatInterval = options.heartbeatInterval ?? 0;
    this.heartbeatTimeout = options.heartbeatTimeout ?? DEFAULT_HEARTBEAT_TIMEOUT;
    this.maxQueueSize = options.maxQueueSize ?? DEFAULT_MAX_QUEUE_SIZE;
    if (options.onMessage) {
      this.messageHandlers.add(options.onMessage);
    }
  }

  connect(): void {
    this.manualDisconnect = false;

    if (this.reconnectTimeout) {
      clearTimeout(this.reconnectTimeout);
      this.reconnectTimeout = null;
    }

    // Detach previous socket before closing so it doesn't trigger reconnect
    if (this.socket) {
      const prev = this.socket;
      this.socket = null;
      prev.onopen = null;
      prev.onclose = null;
      prev.onerror = null;
      prev.onmessage = null;
      try {
        prev.close();
      } catch {
        // ignore
      }
    }

    this.attachLifecycleListeners();

    const socket = new WebSocket(this.url);
    attachDebugSendInterceptor(socket);
    this.socket = socket;

    socket.onopen = () => {
      if (this.socket !== socket) return;
      if (this.manualDisconnect) {
        socket.close();
        return;
      }
      this.reconnectAttempts = 0;
      this.flushOutgoingQueue(socket);
      this.startHeartbeat(socket);
      this.notifyConnectionChange(true);
    };

    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.socket = null;
      this.clearHeartbeatTimers();
      this.notifyConnectionChange(false);

      if (this.manualDisconnect) return;

      if (this.reconnect && this.reconnectAttempts < this.maxReconnectAttempts) {
        const delay = computeBackoffDelay(this.reconnectInterval, this.reconnectAttempts);
        this.reconnectTimeout = setTimeout(() => {
          this.reconnectTimeout = null;
          if (this.manualDisconnect) return;
          this.reconnectAttempts++;
          this.connect();
        }, delay);
      }
    };

    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      this.clearHeartbeatTimeout();

      let data: unknown;
      try {
        data = JSON.parse(event.data);
      } catch (error) {
        console.error('[Refast] Error parsing WebSocket message:', error);
        return;
      }

      if (isDebugEnabled()) {
        try {
          refastBus.emit('refast:debug-message', {
            direction: 'in',
            message: data,
            timestamp: Date.now(),
          });
        } catch (error) {
          console.error('[Refast] Error emitting debug message:', error);
        }
      }

      if (
        data !== null &&
        typeof data === 'object' &&
        (data as Record<string, unknown>).type === 'pong'
      ) {
        return;
      }

      this.messageHandlers.forEach((handler) => {
        try {
          handler(data);
        } catch (error) {
          console.error('[Refast] Error in WebSocket message handler:', error);
        }
      });
    };
  }

  disconnect(): void {
    this.manualDisconnect = true;
    this.clearHeartbeatTimers();
    this.detachLifecycleListeners();

    if (this.reconnectTimeout) {
      clearTimeout(this.reconnectTimeout);
      this.reconnectTimeout = null;
    }

    if (this.socket) {
      const socket = this.socket;
      this.socket = null;
      socket.onopen = null;
      socket.onclose = null;
      socket.onerror = null;
      socket.onmessage = null;
      try {
        socket.close();
      } catch {
        // ignore
      }
    }

    this.outgoingQueue = [];
    this.reconnectAttempts = 0;
  }

  send(data: unknown): boolean {
    const serialized = JSON.stringify(data);
    if (this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(serialized);
      return true;
    }

    if (!this.manualDisconnect && this.maxQueueSize > 0) {
      if (this.outgoingQueue.length >= this.maxQueueSize) {
        this.outgoingQueue.shift();
      }
      this.outgoingQueue.push(serialized);
    }
    return false;
  }

  onMessage(handler: (data: unknown) => void): () => void {
    this.messageHandlers.add(handler);
    return () => this.messageHandlers.delete(handler);
  }

  onConnectionChange(handler: (connected: boolean) => void): () => void {
    this.connectionHandlers.add(handler);
    return () => this.connectionHandlers.delete(handler);
  }

  private notifyConnectionChange(connected: boolean): void {
    this.connectionHandlers.forEach((handler) => {
      try {
        handler(connected);
      } catch (error) {
        console.error('[Refast] Error in WebSocket connection handler:', error);
      }
    });
  }

  private flushOutgoingQueue(socket: WebSocket): void {
    if (this.outgoingQueue.length === 0) return;
    const queued = this.outgoingQueue.splice(0, this.outgoingQueue.length);
    for (let i = 0; i < queued.length; i++) {
      if (socket.readyState !== WebSocket.OPEN) {
        this.outgoingQueue.unshift(...queued.slice(i));
        break;
      }
      try {
        socket.send(queued[i]);
      } catch (error) {
        console.error('[Refast] Failed to flush queued WebSocket message:', error);
      }
    }
  }

  private startHeartbeat(socket: WebSocket): void {
    this.clearHeartbeatTimers();
    if (!this.heartbeatInterval || this.heartbeatInterval <= 0) return;

    this.heartbeatIntervalId = setInterval(() => {
      if (this.socket !== socket || socket.readyState !== WebSocket.OPEN) {
        this.clearHeartbeatTimers();
        return;
      }

      try {
        socket.send(JSON.stringify({ type: 'ping', ts: Date.now() }));
      } catch {
        try {
          socket.close();
        } catch {
          // ignore
        }
        return;
      }

      if (this.heartbeatTimeoutId === null) {
        this.heartbeatTimeoutId = setTimeout(() => {
          this.heartbeatTimeoutId = null;
          if (this.socket === socket && socket.readyState === WebSocket.OPEN) {
            console.warn('[Refast] WebSocket heartbeat timed out; closing stale socket');
            socket.close();
          }
        }, this.heartbeatTimeout);
      }
    }, this.heartbeatInterval);
  }

  private clearHeartbeatTimeout(): void {
    if (this.heartbeatTimeoutId !== null) {
      clearTimeout(this.heartbeatTimeoutId);
      this.heartbeatTimeoutId = null;
    }
  }

  private clearHeartbeatTimers(): void {
    if (this.heartbeatIntervalId !== null) {
      clearInterval(this.heartbeatIntervalId);
      this.heartbeatIntervalId = null;
    }
    this.clearHeartbeatTimeout();
  }

  private attachLifecycleListeners(): void {
    if (!this.reconnect || typeof window === 'undefined' || this.boundOnlineHandler) return;

    const triggerRecovery = () => {
      if (this.manualDisconnect) return;
      const readyState = this.socket?.readyState;
      if (readyState === WebSocket.OPEN || readyState === WebSocket.CONNECTING) {
        return;
      }
      if (this.reconnectTimeout) {
        clearTimeout(this.reconnectTimeout);
        this.reconnectTimeout = null;
      }
      this.reconnectAttempts = 0;
      this.connect();
    };

    this.boundOnlineHandler = () => {
      triggerRecovery();
    };

    this.boundVisibilityHandler = () => {
      if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
        triggerRecovery();
      }
    };

    window.addEventListener('online', this.boundOnlineHandler);
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', this.boundVisibilityHandler);
    }
  }

  private detachLifecycleListeners(): void {
    if (typeof window !== 'undefined' && this.boundOnlineHandler) {
      window.removeEventListener('online', this.boundOnlineHandler);
      this.boundOnlineHandler = null;
    }
    if (typeof document !== 'undefined' && this.boundVisibilityHandler) {
      document.removeEventListener('visibilitychange', this.boundVisibilityHandler);
      this.boundVisibilityHandler = null;
    }
  }

  get isConnected(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  get queuedMessageCount(): number {
    return this.outgoingQueue.length;
  }
}
