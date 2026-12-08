import React, { Component, useEffect, useMemo, useCallback, useRef, Suspense, lazy } from 'react';
import { ComponentRenderer } from './components/ComponentRenderer';
import { ToastManager } from './components/ToastManager';
import { EventManagerProvider, useEventManager } from './events/EventManager';
import { useWebSocket, buildWebSocketUrl } from './events/WebSocketClient';
import { useStateManager } from './state/StateManager';
import { persistentStateManager } from './state/PersistentStateManager';
import { ComponentTree, UpdateMessage } from './types';
import { refastBus } from './utils/eventBus';

const DebugPanel = lazy(() => import('./components/DebugPanel'));

const MAX_EARLY_BUFFER_SIZE = 50;

// Extend Window interface for initial data
declare global {
  interface Window {
    __REFAST_INITIAL_DATA__?: ComponentTree;
    __REFAST_CONFIG__?: {
      wsUrl?: string;
      csrfToken?: string;
      heartbeatInterval?: number;
      heartbeatTimeout?: number;
    };
    __REFAST_DEBUG__?: boolean;
  }
}

interface AppErrorBoundaryProps {
  children: React.ReactNode;
}

interface AppErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

/**
 * Top-level error boundary with recoverable retry/reload UI so an unexpected
 * root-level failure never leaves users on a blank white screen.
 */
export class AppErrorBoundary extends Component<AppErrorBoundaryProps, AppErrorBoundaryState> {
  constructor(props: AppErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error: Error): AppErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error?.message || 'An unexpected rendering error occurred.',
    };
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo): void {
    console.error('[Refast] Uncaught application error:', error, errorInfo);
    if (typeof window !== 'undefined' && window.__REFAST_DEBUG__ === true) {
      refastBus.emit('refast:debug-error', {
        type: 'Application Render Error',
        message: error.message,
        timestamp: Date.now(),
        details: {
          stack: error.stack,
          componentStack: errorInfo.componentStack,
        },
      });
    }
  }

  private handleRetry = (): void => {
    this.setState({ hasError: false, errorMessage: '' });
  };

  private handleReload = (): void => {
    if (typeof window !== 'undefined' && window.location) {
      window.location.reload();
    }
  };

  render(): React.ReactNode {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          data-refast-app-error="true"
          style={{
            display: 'flex',
            minHeight: '100vh',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '24px',
            fontFamily: 'system-ui, -apple-system, sans-serif',
          }}
        >
          <div
            style={{
              maxWidth: '480px',
              width: '100%',
              border: '1px solid rgba(239, 68, 68, 0.35)',
              borderRadius: '12px',
              padding: '24px',
              background: 'rgba(239, 68, 68, 0.04)',
            }}
          >
            <h2 style={{ margin: '0 0 8px 0', fontSize: '18px', fontWeight: 600 }}>
              Something went wrong
            </h2>
            <p style={{ margin: '0 0 16px 0', fontSize: '14px', opacity: 0.8 }}>
              {this.state.errorMessage}
            </p>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                type="button"
                onClick={this.handleRetry}
                style={{
                  padding: '8px 14px',
                  borderRadius: '6px',
                  border: '1px solid currentColor',
                  background: 'transparent',
                  cursor: 'pointer',
                  fontSize: '13px',
                  fontWeight: 500,
                }}
              >
                Try Again
              </button>
              <button
                type="button"
                onClick={this.handleReload}
                style={{
                  padding: '8px 14px',
                  borderRadius: '6px',
                  border: 'none',
                  background: '#ef4444',
                  color: '#ffffff',
                  cursor: 'pointer',
                  fontSize: '13px',
                  fontWeight: 500,
                }}
              >
                Reload Page
              </button>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

interface RefastAppProps {
  initialTree?: ComponentTree;
  wsUrl?: string;
  className?: string;
}

/**
 * Main Refast application component.
 */
export function RefastApp({ initialTree, wsUrl, className }: RefastAppProps): React.ReactElement<any> {
  return (
    <AppErrorBoundary>
      <RefastAppInner initialTree={initialTree} wsUrl={wsUrl} className={className} />
    </AppErrorBoundary>
  );
}

function RefastAppInner({
  initialTree,
  wsUrl,
  className,
}: RefastAppProps): React.ReactElement<any> {
  // Get initial data from window if not provided
  const tree = useMemo(() => {
    if (initialTree) return initialTree;

    const windowData = window.__REFAST_INITIAL_DATA__;
    return windowData || null;
  }, [initialTree]);

  // Get config from window
  const config = useMemo(() => {
    return window.__REFAST_CONFIG__ || {};
  }, []);

  // WebSocket connection (parses incoming frames ONCE and exposes subscribeMessage)
  const { socket, isConnected, isConnecting, reconnectAttempts, send, subscribeMessage } =
    useWebSocket({
      url: wsUrl || config.wsUrl || buildWebSocketUrl('/ws'),
      reconnect: true,
      maxReconnectAttempts: 10,
      heartbeatInterval: config.heartbeatInterval ?? 30000,
      heartbeatTimeout: config.heartbeatTimeout ?? 10000,
    });

  // State management
  const {
    componentTree,
    setComponentTree,
    mergeComponentTree,
    updateComponent,
    handleUpdate,
  } = useStateManager(tree || undefined);

  // Track whether an initial component tree is present so early server messages
  // arriving before page_render can be buffered and replayed once the tree mounts.
  const hasTreeRef = useRef<boolean>(Boolean(tree));
  const earlyBufferRef = useRef<UpdateMessage[]>([]);

  useEffect(() => {
    hasTreeRef.current = Boolean(componentTree);
  }, [componentTree]);

  // Flush buffered early update/toast messages once the initial tree & ToastManager mount
  useEffect(() => {
    if (!componentTree || earlyBufferRef.current.length === 0) return;
    const buffered = earlyBufferRef.current.splice(0, earlyBufferRef.current.length);
    for (const msg of buffered) {
      handleUpdate(msg);
    }
  }, [componentTree, handleUpdate]);

  // Initialize persistent state manager with WebSocket
  useEffect(() => {
    if (socket) {
      persistentStateManager.setWebSocket(socket);
      return () => {
        persistentStateManager.reset();
      };
    }
    return () => {
      persistentStateManager.reset();
    };
  }, [socket]);

  // Handle page_render via the single pre-parsed WebSocket stream.
  // On reconnect (when a previous tree already exists), mergeComponentTree uses
  // diffAndMerge to preserve unchanged subtrees and local UI state.
  useEffect(() => {
    return subscribeMessage((rawMsg) => {
      if (!rawMsg || typeof rawMsg !== 'object') return;
      const message = rawMsg as UpdateMessage;

      if (message.type === 'page_render' && message.component) {
        mergeComponentTree(message.component);
      }
    });
  }, [subscribeMessage, mergeComponentTree]);

  // Fetch page data from server (used for refresh events)
  const fetchPage = useCallback(async () => {
    try {
      const path = window.location.pathname + window.location.search;
      const response = await fetch(`/api/page?path=${encodeURIComponent(path)}`);
      if (response.ok) {
        const data = await response.json();
        if (data.component) {
          setComponentTree(data.component);
        }
      }
    } catch (error) {
      console.error('[Refast] Failed to fetch page:', error);
    }
  }, [setComponentTree]);

  // Listen for browser back/forward navigation (popstate)
  useEffect(() => {
    const handlePopState = () => {
      send({
        type: 'navigate',
        path: window.location.pathname + window.location.search,
      });
    };

    window.addEventListener('popstate', handlePopState);
    return () => {
      window.removeEventListener('popstate', handlePopState);
    };
  }, [send]);

  // Listen for refresh events
  useEffect(() => {
    return refastBus.on('refast:refresh', () => {
      void fetchPage();
    });
  }, [fetchPage]);

  // Wrapper to match the expected signature
  const handleComponentUpdate = useCallback(
    (id: string, component: ComponentTree | null, operation?: string) => {
      updateComponent(id, component, operation || 'replace');
    },
    [updateComponent]
  );

  // Route update messages from EventManager, buffering early `update` / `toast`
  // messages that arrive before initial `page_render` has mounted the tree.
  const handleBufferedUpdate = useCallback(
    (message: UpdateMessage) => {
      if (!hasTreeRef.current && (message.type === 'update' || message.type === 'toast')) {
        if (earlyBufferRef.current.length >= MAX_EARLY_BUFFER_SIZE) {
          earlyBufferRef.current.shift();
        }
        earlyBufferRef.current.push(message);
        return;
      }
      handleUpdate(message);
    },
    [handleUpdate]
  );

  // Hide the pure-HTML loading overlay once we have a component tree to render.
  useEffect(() => {
    if (componentTree) {
      const overlay = document.getElementById('refast-loading-overlay');
      if (overlay) {
        overlay.style.display = 'none';
      }
    }
  }, [componentTree]);

  // Strictly require boolean true (blocks DOM clobbering via <div id="__REFAST_DEBUG__">)
  const isDebug = typeof window !== 'undefined' && window.__REFAST_DEBUG__ === true;

  // Mount EventManagerProvider immediately (even before page_render arrives) so
  // store_ready, store_update, theme_update, and early server messages are never dropped.
  return (
    <EventManagerProvider
      websocket={socket}
      subscribeMessage={subscribeMessage}
      onComponentUpdate={handleComponentUpdate}
    >
      <UpdateHandlerBridge onUpdate={handleBufferedUpdate} />
      {componentTree ? (
        <RefastAppContent
          tree={componentTree}
          isConnected={isConnected}
          isConnecting={isConnecting}
          reconnectAttempts={reconnectAttempts}
          className={className}
        />
      ) : null}
      {componentTree && isDebug && (
        <Suspense fallback={null}>
          <DebugPanel />
        </Suspense>
      )}
    </EventManagerProvider>
  );
}

/**
 * Registers the state update handler with EventManager immediately on mount,
 * before `componentTree` is populated by `page_render`.
 */
function UpdateHandlerBridge({
  onUpdate,
}: {
  onUpdate: (message: UpdateMessage) => void;
}): null {
  const { onUpdate: registerUpdateHandler } = useEventManager();

  useEffect(() => {
    return registerUpdateHandler(onUpdate);
  }, [registerUpdateHandler, onUpdate]);

  return null;
}

interface RefastAppContentProps {
  tree: ComponentTree;
  isConnected: boolean;
  isConnecting: boolean;
  reconnectAttempts: number;
  className?: string;
}

function RefastAppContent({
  tree,
  isConnected,
  isConnecting,
  reconnectAttempts,
  className,
}: RefastAppContentProps): React.ReactElement<any> {
  return (
    <div
      className={`refast-app ${className || ''}`}
      data-connected={isConnected}
      data-connecting={isConnecting}
      data-reconnect-attempts={reconnectAttempts}
    >
      <ComponentRenderer tree={tree} />
      <ToastManager />
    </div>
  );
}

// Export for standalone use
export default RefastApp;
