import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent, renderHook } from '@testing-library/react';
import { WebSocketClient, useWebSocket, computeBackoffDelay } from '../WebSocketClient';
import {
  EventManagerProvider,
  useEventManager,
  invokeSafeBoundMethod,
  registerBoundMethods,
  applyThemeUpdate,
  isValidCssVarName,
  isValidCssValue,
} from '../EventManager';
import { RefastApp, AppErrorBoundary } from '../../App';
import { ConnectionStatus } from '../../components/shadcn/ConnectionStatus';
import { componentRegistry } from '../../components/registry';

/**
 * Controllable mock WebSocket for testing reconnects, heartbeats, queues, and parsing.
 */
class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  url: string;
  readyState: number = MockWebSocket.CONNECTING;
  sent: string[] = [];
  onopen: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  private listeners: Map<string, Set<EventListener>> = new Map();

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  addEventListener(type: string, listener: EventListener, options?: { once?: boolean }): void {
    if (!this.listeners.has(type)) this.listeners.set(type, new Set());
    if (options?.once) {
      const wrapped: EventListener = (ev) => {
        this.removeEventListener(type, wrapped);
        listener(ev);
      };
      this.listeners.get(type)!.add(wrapped);
    } else {
      this.listeners.get(type)!.add(listener);
    }
  }

  removeEventListener(type: string, listener: EventListener): void {
    this.listeners.get(type)?.delete(listener);
  }

  send(data: string): void {
    if (this.readyState !== MockWebSocket.OPEN) {
      throw new Error('WebSocket is not open');
    }
    this.sent.push(data);
  }

  close(): void {
    if (this.readyState === MockWebSocket.CLOSED) return;
    this.readyState = MockWebSocket.CLOSED;
    const ev = new Event('close') as CloseEvent;
    this.onclose?.(ev);
    this.listeners.get('close')?.forEach((fn) => fn(ev));
  }

  simulateOpen(): void {
    this.readyState = MockWebSocket.OPEN;
    const ev = new Event('open');
    this.onopen?.(ev);
    this.listeners.get('open')?.forEach((fn) => fn(ev));
  }

  simulateMessage(payload: unknown): void {
    const raw = typeof payload === 'string' ? payload : JSON.stringify(payload);
    const ev = { data: raw } as MessageEvent;
    this.onmessage?.(ev);
    this.listeners.get('message')?.forEach((fn) => fn(ev));
  }

  simulateClose(): void {
    this.readyState = MockWebSocket.CLOSED;
    const ev = new Event('close') as CloseEvent;
    this.onclose?.(ev);
    this.listeners.get('close')?.forEach((fn) => fn(ev));
  }
}

describe('HIGH-13: WebSocketClient & useWebSocket resilience', () => {
  const OriginalWebSocket = globalThis.WebSocket;

  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.useFakeTimers();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (globalThis as any).WebSocket = MockWebSocket;
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (globalThis as any).WebSocket = OriginalWebSocket;
  });

  it('computeBackoffDelay applies exponential backoff with equal jitter capped at 30s', () => {
    vi.spyOn(Math, 'random').mockReturnValue(0);
    expect(computeBackoffDelay(1000, 0)).toBe(500);
    expect(computeBackoffDelay(1000, 1)).toBe(1000);
    expect(computeBackoffDelay(1000, 10)).toBe(15000); // 0.5 * 30000

    vi.spyOn(Math, 'random').mockReturnValue(1);
    expect(computeBackoffDelay(1000, 0)).toBe(1000);
    expect(computeBackoffDelay(1000, 1)).toBe(2000);
    expect(computeBackoffDelay(1000, 10)).toBe(30000); // 1.0 * 30000
  });

  it('WebSocketClient.disconnect() never triggers a reconnect loop', () => {
    const client = new WebSocketClient({
      url: 'ws://localhost/ws',
      reconnect: true,
      reconnectInterval: 1000,
      maxReconnectAttempts: 5,
    });

    client.connect();
    expect(MockWebSocket.instances).toHaveLength(1);
    MockWebSocket.instances[0].simulateOpen();

    client.disconnect();
    vi.advanceTimersByTime(60000);
    expect(MockWebSocket.instances).toHaveLength(1);
  });

  it('useWebSocket.disconnect() never triggers a reconnect loop', () => {
    const { result } = renderHook(() =>
      useWebSocket({
        url: 'ws://localhost/ws',
        reconnect: true,
        reconnectInterval: 1000,
        maxReconnectAttempts: 5,
      })
    );

    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(MockWebSocket.instances).toHaveLength(1);

    act(() => {
      MockWebSocket.instances[0].simulateOpen();
    });
    expect(result.current.isConnected).toBe(true);

    act(() => {
      result.current.disconnect();
    });

    act(() => {
      vi.advanceTimersByTime(60000);
    });
    expect(MockWebSocket.instances).toHaveLength(1);
  });

  it('heartbeat sends ping, accepts pong silently, and closes stale half-open sockets to trigger reconnect', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    const received: unknown[] = [];

    const client = new WebSocketClient({
      url: 'ws://localhost/ws',
      reconnect: true,
      reconnectInterval: 1000,
      maxReconnectAttempts: 3,
      heartbeatInterval: 5000,
      heartbeatTimeout: 2000,
    });
    client.onMessage((msg) => received.push(msg));
    client.connect();

    const ws1 = MockWebSocket.instances[0];
    ws1.simulateOpen();

    // First heartbeat ping -> server replies with pong
    vi.advanceTimersByTime(5000);
    expect(ws1.sent.map((s) => JSON.parse(s).type)).toEqual(['ping']);
    ws1.simulateMessage({ type: 'pong', ts: 123 });
    expect(received).toHaveLength(0); // pong not forwarded to app handlers

    // Wait past heartbeatTimeout -> socket stays open because pong cleared the timeout
    vi.advanceTimersByTime(3000);
    expect(ws1.readyState).toBe(MockWebSocket.OPEN);

    // Next ping -> server does NOT respond -> stale timeout closes socket & reconnect runs
    vi.advanceTimersByTime(2000); // t=10000 -> second ping sent
    expect(ws1.sent).toHaveLength(2);
    vi.advanceTimersByTime(2000); // t=12000 -> heartbeatTimeout expires -> closes ws1
    expect(ws1.readyState).toBe(MockWebSocket.CLOSED);

    // Backoff timer runs and opens ws2
    vi.advanceTimersByTime(2000);
    expect(MockWebSocket.instances).toHaveLength(2);

    client.disconnect();
  });

  it('recovers exhausted reconnectAttempts on window online and visibilitychange events', () => {
    const client = new WebSocketClient({
      url: 'ws://localhost/ws',
      reconnect: true,
      reconnectInterval: 1000,
      maxReconnectAttempts: 1,
    });

    client.connect();
    expect(MockWebSocket.instances).toHaveLength(1);

    // First disconnect -> schedules 1 retry
    MockWebSocket.instances[0].simulateClose();
    vi.advanceTimersByTime(2000);
    expect(MockWebSocket.instances).toHaveLength(2);

    // Second disconnect -> maxReconnectAttempts (1) exhausted, no further retries
    MockWebSocket.instances[1].simulateClose();
    vi.advanceTimersByTime(60000);
    expect(MockWebSocket.instances).toHaveLength(2);

    // Browser comes back online -> resets attempts and reconnects
    window.dispatchEvent(new Event('online'));
    expect(MockWebSocket.instances).toHaveLength(3);

    // Close again & exhaust -> visibilitychange to 'visible' reconnects
    MockWebSocket.instances[2].simulateClose();
    vi.advanceTimersByTime(2000);
    expect(MockWebSocket.instances).toHaveLength(4);
    MockWebSocket.instances[3].simulateClose();
    vi.advanceTimersByTime(60000);
    expect(MockWebSocket.instances).toHaveLength(4);

    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: 'visible',
    });
    document.dispatchEvent(new Event('visibilitychange'));
    expect(MockWebSocket.instances).toHaveLength(5);

    client.disconnect();
  });

  it('queues outgoing messages up to maxQueueSize (50) while disconnected and flushes FIFO on open', () => {
    const client = new WebSocketClient({
      url: 'ws://localhost/ws',
      maxQueueSize: 50,
    });

    client.connect();
    // Send 55 messages before socket opens -> oldest 5 evicted, newest 50 retained
    for (let i = 0; i < 55; i++) {
      expect(client.send({ type: 'event', seq: i })).toBe(false);
    }
    expect(client.queuedMessageCount).toBe(50);

    const ws = MockWebSocket.instances[0];
    ws.simulateOpen();

    expect(client.queuedMessageCount).toBe(0);
    expect(ws.sent).toHaveLength(50);
    expect(JSON.parse(ws.sent[0]).seq).toBe(5);
    expect(JSON.parse(ws.sent[49]).seq).toBe(54);

    client.disconnect();
  });

  it('parses each incoming JSON message once and isolates handler exceptions', () => {
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    const parseSpy = vi.spyOn(JSON, 'parse');

    const client = new WebSocketClient({ url: 'ws://localhost/ws' });
    const receivedBySecond: unknown[] = [];

    client.onMessage(() => {
      throw new Error('Handler boom');
    });
    client.onMessage((msg) => {
      receivedBySecond.push(msg);
    });

    client.connect();
    const ws = MockWebSocket.instances[0];
    ws.simulateOpen();

    parseSpy.mockClear();
    ws.simulateMessage({ type: 'event', data: { ok: true } });

    expect(parseSpy).toHaveBeenCalledTimes(1);
    expect(receivedBySecond).toEqual([{ type: 'event', data: { ok: true } }]);
    // Error was logged as handler error, NOT JSON parse error
    expect(errorSpy).toHaveBeenCalledWith(
      '[Refast] Error in WebSocket message handler:',
      expect.any(Error)
    );

    client.disconnect();
  });

  it('EventManagerProvider queues callbacks during reconnect and flushes on open', () => {
    let capturedInvoke: ((id: string, data: Record<string, unknown>) => void) | null = null;
    function Harness() {
      const { invokeCallback } = useEventManager();
      capturedInvoke = invokeCallback;
      return null;
    }

    const { rerender } = render(
      React.createElement(EventManagerProvider, {
        websocket: null,
        children: React.createElement(Harness),
      })
    );

    act(() => {
      capturedInvoke!('cb_1', { a: 1 });
      capturedInvoke!('cb_2', { b: 2 });
    });

    const ws = new MockWebSocket('ws://localhost/ws');
    rerender(
      React.createElement(EventManagerProvider, {
        websocket: ws as unknown as WebSocket,
        children: React.createElement(Harness),
      })
    );

    expect(ws.sent).toHaveLength(0);
    act(() => {
      ws.simulateOpen();
    });

    expect(ws.sent).toHaveLength(2);
    expect(JSON.parse(ws.sent[0]).callbackId).toBe('cb_1');
    expect(JSON.parse(ws.sent[1]).callbackId).toBe('cb_2');
  });

  it('RefastApp parses frames once, buffers early updates before page_render, and preserves UI on reconnect page_render', () => {
    const TestBox = ({ id, text }: { id?: string; text?: string }) =>
      React.createElement('div', { 'data-testid': id }, text);
    componentRegistry.register('TestWsBox', TestBox);

    const parseSpy = vi.spyOn(JSON, 'parse');
    render(React.createElement(RefastApp, { wsUrl: 'ws://localhost/ws' }));

    act(() => {
      vi.advanceTimersByTime(150);
    });

    const ws = MockWebSocket.instances[0];
    act(() => {
      ws.simulateOpen();
    });

    parseSpy.mockClear();

    // Send early update BEFORE page_render arrives -> buffered instead of dropped!
    act(() => {
      ws.simulateMessage({
        type: 'update',
        targetId: 'box-1',
        operation: 'update_props',
        props: { text: 'Updated Early' },
      });
    });

    // Only 1 JSON.parse for that message across the whole app!
    expect(parseSpy).toHaveBeenCalledTimes(1);

    // Now deliver initial page_render
    act(() => {
      ws.simulateMessage({
        type: 'page_render',
        component: {
          type: 'TestWsBox',
          id: 'box-1',
          props: { text: 'Initial' },
          children: [],
        },
      });
    });

    expect(screen.getByTestId('box-1')).toHaveTextContent('Updated Early');

    // Reconnect page_render with same id/type preserves DOM element identity via diffAndMerge
    const domBefore = screen.getByTestId('box-1');
    act(() => {
      ws.simulateMessage({
        type: 'page_render',
        component: {
          type: 'TestWsBox',
          id: 'box-1',
          props: { text: 'After Reconnect' },
          children: [],
        },
      });
    });

    const domAfter = screen.getByTestId('box-1');
    expect(domAfter).toBe(domBefore);
    expect(domAfter).toHaveTextContent('After Reconnect');
  });
});

describe('CRIT-06: Safe bound_method_call allowlist & ConnectionStatus', () => {
  afterEach(() => {
    document.body.innerHTML = '';
    vi.restoreAllMocks();
  });

  it('allows safe native DOM methods and explicitly registered Refast methods', () => {
    const input = document.createElement('input');
    input.id = 'safe-input';
    document.body.appendChild(input);

    const focusSpy = vi.spyOn(input, 'focus');
    expect(invokeSafeBoundMethod('safe-input', 'focus')).toBe(true);
    expect(focusSpy).toHaveBeenCalledTimes(1);

    const customSpy = vi.fn();
    const cleanup = registerBoundMethods(input, { customReset: customSpy });
    expect(invokeSafeBoundMethod('safe-input', 'customReset', ['arg1'], { opt: true })).toBe(true);
    expect(customSpy).toHaveBeenCalledWith('arg1', { opt: true });

    cleanup();
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    expect(invokeSafeBoundMethod('safe-input', 'customReset')).toBe(false);
  });

  it('blocks dangerous DOM methods (insertAdjacentHTML, setAttribute, remove, submit, innerHTML, constructor)', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    const div = document.createElement('div');
    div.id = 'victim';
    document.body.appendChild(div);

    const dangerous = [
      'insertAdjacentHTML',
      'setAttribute',
      'remove',
      'innerHTML',
      'outerHTML',
      'submit',
      'constructor',
      '__proto__',
      'eval',
    ];

    for (const method of dangerous) {
      expect(invokeSafeBoundMethod('victim', method, ['beforeend', '<img src=x onerror=alert(1)>'])).toBe(
        false
      );
    }
    expect(div.innerHTML).toBe('');
    expect(document.getElementById('victim')).toBe(div);
  });

  it('ConnectionStatus refuses to execute raw jsFunction strings via new Function', async () => {
    vi.useFakeTimers();
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const onDisconnectFn = vi.fn();
    const pwned = vi.fn();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (window as any).__PWNED__ = pwned;

    const appDiv = document.createElement('div');
    appDiv.className = 'refast-app';
    appDiv.setAttribute('data-connected', 'true');
    document.body.appendChild(appDiv);

    render(
      React.createElement(ConnectionStatus, {
        debounceMs: 10,
        onDisconnect: onDisconnectFn,
        jsOnDisconnect: { jsFunction: 'window.__PWNED__()' },
      })
    );

    // Flip connection state to false
    act(() => {
      appDiv.setAttribute('data-connected', 'false');
    });

    await act(async () => {
      // Flush MutationObserver microtasks & debounce timer
      await Promise.resolve();
      vi.advanceTimersByTime(50);
    });

    expect(onDisconnectFn).toHaveBeenCalledWith({ type: 'disconnect' });
    expect(pwned).not.toHaveBeenCalled();
    expect(warnSpy).toHaveBeenCalledWith(
      expect.stringContaining('Refusing to evaluate raw jsFunction string')
    );

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    delete (window as any).__PWNED__;
    vi.useRealTimers();
  });
});

describe('CRIT-07: applyThemeUpdate CSS injection defense, CSP nonce, .dark --radius & defaultMode', () => {
  beforeEach(() => {
    document.head.innerHTML = '';
    document.documentElement.className = '';
    document.body.style.cssText = '';
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('validates CSS variable names and rejects injection values', () => {
    expect(isValidCssVarName('--primary')).toBe(true);
    expect(isValidCssVarName('--chart-1')).toBe(true);
    expect(isValidCssVarName('primary')).toBe(false);
    expect(isValidCssVarName('--a: red; } body {')).toBe(false);

    expect(isValidCssValue('222.2 47.4% 11.2%')).toBe(true);
    expect(isValidCssValue('0.5rem')).toBe(true);
    expect(isValidCssValue('red; } body { background: black }')).toBe(false);
    expect(isValidCssValue('url(https://evil.com/steal)')).toBe(false);
    expect(isValidCssValue('</style><script>alert(1)</script>')).toBe(false);
    expect(isValidCssValue('@import "https://evil.com/x.css"')).toBe(false);
    expect(isValidCssValue('red /* comment */')).toBe(false);
  });

  it('applies csp-nonce, strips malicious rules, mirrors --radius to .dark, and honors defaultMode', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});

    const meta = document.createElement('meta');
    meta.name = 'csp-nonce';
    meta.content = 'nonce-xyz-123';
    document.head.appendChild(meta);

    applyThemeUpdate({
      light: {
        '--primary': '210 100% 50%',
        '--evil; } body { color: red': '0 0% 0%',
        '--background': 'url(https://evil.com/exfil)',
      },
      dark: {
        '--primary': '210 90% 60%',
        '--accent': '</style><script>alert(1)</script>',
      },
      radius: '0.75rem',
      fontFamily: 'Inter, sans-serif',
      defaultMode: 'dark',
    });

    const styleEl = document.querySelector('style[data-refast-theme-runtime]') as HTMLStyleElement;
    expect(styleEl).not.toBeNull();
    expect(styleEl.getAttribute('nonce')).toBe('nonce-xyz-123');

    const css = styleEl.textContent || '';
    expect(css).toContain('--primary: 210 100% 50%;');
    expect(css).toContain('--primary: 210 90% 60%;');
    expect(css).not.toContain('evil');
    expect(css).not.toContain('url(');
    expect(css).not.toContain('<script>');

    // --radius applied in BOTH :root and .dark
    const rootBlock = css.split('.dark')[0];
    const darkBlock = css.split('.dark')[1];
    expect(rootBlock).toContain('--radius: 0.75rem;');
    expect(darkBlock).toContain('--radius: 0.75rem;');

    // fontFamily & defaultMode applied
    expect(document.body.style.fontFamily).toContain('Inter');
    expect(document.documentElement.classList.contains('dark')).toBe(true);
  });
});

describe('HIGH-15: AppErrorBoundary recovery', () => {
  it('catches root render errors and recovers when Try Again is clicked', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    let shouldThrow = true;

    function FlakyRoot() {
      if (shouldThrow) {
        throw new Error('Root explosion');
      }
      return React.createElement('div', null, 'Recovered OK');
    }

    render(
      React.createElement(AppErrorBoundary, {
        children: React.createElement(FlakyRoot),
      })
    );

    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('Root explosion')).toBeInTheDocument();

    shouldThrow = false;
    fireEvent.click(screen.getByRole('button', { name: 'Try Again' }));
    expect(screen.getByText('Recovered OK')).toBeInTheDocument();
  });
});
