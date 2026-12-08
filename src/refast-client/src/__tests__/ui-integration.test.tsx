import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent, waitFor, renderHook } from '@testing-library/react';
import '../components/register-full';
import { RefastApp, AppErrorBoundary } from '../App';
import { ComponentRenderer } from '../components/ComponentRenderer';
import { componentRegistry } from '../components/registry';
import { Iframe } from '../components/shadcn/utility';
import { persistentStateManager } from '../state/PersistentStateManager';
import { useWebSocket } from '../events/WebSocketClient';
import { ComponentTree } from '../types';

// ---------------------------------------------------------------------------
// Controllable MockWebSocket
// ---------------------------------------------------------------------------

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

function parseSentMessages(ws: MockWebSocket): Array<Record<string, unknown>> {
  return ws.sent.map((raw) => JSON.parse(raw) as Record<string, unknown>);
}

async function bootAppWithSocket(wsUrl = 'ws://localhost/ws'): Promise<MockWebSocket> {
  await waitFor(() => {
    expect(MockWebSocket.instances.length).toBeGreaterThanOrEqual(1);
  });
  const ws = MockWebSocket.instances[MockWebSocket.instances.length - 1];
  expect(ws.url).toBe(wsUrl);
  act(() => {
    ws.simulateOpen();
  });
  return ws;
}

// ---------------------------------------------------------------------------
// Test suite
// ---------------------------------------------------------------------------

describe('Refast Client UI Integration & Adversarial Security Suite', () => {
  const OriginalWebSocket = globalThis.WebSocket;
  const originalLocalStorageDesc = Object.getOwnPropertyDescriptor(window, 'localStorage');
  const originalSessionStorageDesc = Object.getOwnPropertyDescriptor(window, 'sessionStorage');

  beforeEach(() => {
    MockWebSocket.instances = [];
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (globalThis as any).WebSocket = MockWebSocket;
    persistentStateManager.reset();
    document.body.innerHTML = '';
    document.head.innerHTML = '';
    document.documentElement.className = '';
    delete window.__REFAST_CONFIG__;
    delete window.__REFAST_INITIAL_DATA__;
    delete window.__REFAST_DEBUG__;
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (globalThis as any).WebSocket = OriginalWebSocket;
    persistentStateManager.reset();
    if (originalLocalStorageDesc) {
      Object.defineProperty(window, 'localStorage', originalLocalStorageDesc);
    }
    if (originalSessionStorageDesc) {
      Object.defineProperty(window, 'sessionStorage', originalSessionStorageDesc);
    }
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    delete (window as any).__pwn;
  });

  // =========================================================================
  // 1. Full <App /> Boot & Interactive Callback Flow
  // =========================================================================
  it('1. boots <App />, sends store_init, renders page_render tree, clears loading overlay, handles callback & updates', async () => {
    const overlay = document.createElement('div');
    overlay.id = 'refast-loading-overlay';
    overlay.style.display = 'block';
    document.body.appendChild(overlay);

    render(<RefastApp wsUrl="ws://localhost/ws" />);
    const ws = await bootAppWithSocket();

    // Verify store_init sent on open
    const initFrames = parseSentMessages(ws);
    expect(initFrames.some((m) => m.type === 'store_init')).toBe(true);

    // Server sends page_render with Card, Text, Input, Button
    act(() => {
      ws.simulateMessage({
        type: 'page_render',
        component: {
          type: 'Card',
          id: 'main-card',
          props: { title: 'Dashboard Card' },
          children: [
            {
              type: 'Text',
              id: 'status-text',
              props: {},
              children: ['Initial Status'],
            },
            {
              type: 'Input',
              id: 'name-input',
              props: { placeholder: 'Enter name', value: '' },
              children: [],
            },
            {
              type: 'Button',
              id: 'submit-btn',
              props: {
                variant: 'default',
                on_click: { callbackId: 'on_submit', boundArgs: { source: 'card' } },
              },
              children: ['Submit Action'],
            },
          ],
        },
      });
    });

    // Loading overlay hidden and tree rendered
    expect(overlay.style.display).toBe('none');
    expect(screen.getByText('Dashboard Card')).toBeInTheDocument();
    expect(screen.getByText('Initial Status')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Enter name')).toBeInTheDocument();

    // Clicking Button sends callback frame
    const button = screen.getByRole('button', { name: 'Submit Action' });
    fireEvent.click(button);

    await waitFor(() => {
      const callbacks = parseSentMessages(ws).filter((m) => m.type === 'callback');
      expect(callbacks).toHaveLength(1);
      expect(callbacks[0]).toMatchObject({
        type: 'callback',
        callbackId: 'on_submit',
        data: { source: 'card' },
      });
    });

    // Update: replace on status-text
    act(() => {
      ws.simulateMessage({
        type: 'update',
        targetId: 'status-text',
        operation: 'replace',
        component: {
          type: 'Text',
          id: 'status-text',
          props: {},
          children: ['Replaced Status'],
        },
      });
    });
    expect(screen.queryByText('Initial Status')).not.toBeInTheDocument();
    expect(screen.getByText('Replaced Status')).toBeInTheDocument();

    // Update: update_props on name-input
    act(() => {
      ws.simulateMessage({
        type: 'update',
        targetId: 'name-input',
        operation: 'update_props',
        props: { placeholder: 'Updated Placeholder' },
      });
    });
    expect(screen.getByPlaceholderText('Updated Placeholder')).toBeInTheDocument();

    // Update: append child to main-card
    act(() => {
      ws.simulateMessage({
        type: 'update',
        targetId: 'main-card',
        operation: 'append',
        component: {
          type: 'Text',
          id: 'appended-text',
          props: {},
          children: ['Appended Child'],
        },
      });
    });
    expect(screen.getByText('Appended Child')).toBeInTheDocument();
  });

  // =========================================================================
  // 2. Private Mode / Sandboxed Iframe Boot (localStorage throws SecurityError)
  // =========================================================================
  it('2. boots <App /> cleanly when Storage.prototype and window.localStorage throw SecurityError', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError');
    });
    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      get() {
        throw new DOMException('Blocked', 'SecurityError');
      },
    });
    Object.defineProperty(window, 'sessionStorage', {
      configurable: true,
      get() {
        throw new DOMException('Blocked', 'SecurityError');
      },
    });

    render(<RefastApp wsUrl="ws://localhost/ws" />);
    const ws = await bootAppWithSocket();

    const initFrames = parseSentMessages(ws).filter((m) => m.type === 'store_init');
    expect(initFrames).toHaveLength(1);
    expect(initFrames[0].data).toEqual({ local: {}, session: {} });

    act(() => {
      ws.simulateMessage({
        type: 'store_update',
        updates: [
          { storageType: 'local', operation: 'set', key: 'theme', value: 'dark' },
        ],
      });
      ws.simulateMessage({
        type: 'page_render',
        component: {
          type: 'Text',
          id: 'private-ok',
          props: {},
          children: ['Private Mode Works'],
        },
      });
    });

    expect(screen.getByText('Private Mode Works')).toBeInTheDocument();
    expect(persistentStateManager.get('local', 'theme')).toBe('dark');
  });

  // =========================================================================
  // 3. Batched componentUpdates Streaming with Duplicate targetId
  // =========================================================================
  it('3. applies sequential append_prop updates to the same targetId in a single componentUpdates batch', async () => {
    render(<RefastApp wsUrl="ws://localhost/ws" />);
    const ws = await bootAppWithSocket();

    act(() => {
      ws.simulateMessage({
        type: 'page_render',
        component: {
          type: 'Container',
          id: 'stream-root',
          props: {},
          children: [
            {
              type: 'Markdown',
              id: 'stream-md',
              props: { content: '' },
              children: [],
            },
            {
              type: 'Text',
              id: 'stream-text',
              props: {},
              children: ['Initial'],
            },
          ],
        },
      });
    });

    // Wait for lazy Markdown chunk to finish loading
    await screen.findByTestId('mocked-react-markdown');

    // Send batched componentUpdates with duplicate targetId append_prop on Markdown & Text
    act(() => {
      ws.simulateMessage({
        type: 'update',
        componentUpdates: [
          {
            targetId: 'stream-md',
            operation: 'append_prop',
            propName: 'content',
            value: 'Hello ',
          },
          {
            targetId: 'stream-md',
            operation: 'append_prop',
            propName: 'content',
            value: 'world',
          },
          {
            targetId: 'stream-text',
            operation: 'append',
            component: { type: 'Text', id: 'chunk-1', props: {}, children: [' - A'] },
          },
          {
            targetId: 'stream-text',
            operation: 'append',
            component: { type: 'Text', id: 'chunk-2', props: {}, children: ['B'] },
          },
        ],
      });
    });

    expect(screen.getByTestId('mocked-react-markdown')).toHaveTextContent('Hello world');
    expect(screen.getByText(/Initial/)).toBeInTheDocument();
    expect(screen.getByText(/- A/)).toBeInTheDocument();
    expect(screen.getByText('B')).toBeInTheDocument();
  });

  // =========================================================================
  // 4. WebSocket Resilience: Queue, Reconnect diffAndMerge, Heartbeat, Disconnect
  // =========================================================================
  it('4a. buffers outgoing callbacks while reconnecting, merges page_render via diffAndMerge, and runs heartbeat ping/pong', async () => {
    vi.useFakeTimers();
    vi.spyOn(Math, 'random').mockReturnValue(0.5);
    window.__REFAST_CONFIG__ = {
      heartbeatInterval: 1000,
      heartbeatTimeout: 500,
    };

    const { container, unmount } = render(<RefastApp wsUrl="ws://localhost/ws" />);

    // Advance past the 100ms StrictMode mount delay
    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });

    expect(MockWebSocket.instances).toHaveLength(1);
    const ws1 = MockWebSocket.instances[0];
    act(() => {
      ws1.simulateOpen();
    });

    // Initial page_render with explicit server IDs
    act(() => {
      ws1.simulateMessage({
        type: 'page_render',
        component: {
          type: 'Container',
          id: 'root-box',
          props: {},
          children: [
            { type: 'Text', id: 'stable-node', props: {}, children: ['Stable'] },
            { type: 'Text', id: 'old-server-id', props: {}, children: ['Before Reconnect'] },
            {
              type: 'Button',
              id: 'queued-btn',
              props: { on_click: { callbackId: 'queued_cb', boundArgs: { n: 1 } } },
              children: ['Send Queued'],
            },
          ],
        },
      });
    });

    expect(screen.getByText('Before Reconnect')).toBeInTheDocument();

    // Heartbeat: advance 1000ms -> client emits ping
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    const pings1 = parseSentMessages(ws1).filter((m) => m.type === 'ping');
    expect(pings1).toHaveLength(1);

    // Server responds with pong -> socket stays healthy beyond heartbeatTimeout (500ms)
    act(() => {
      ws1.simulateMessage({ type: 'pong', ts: pings1[0].ts });
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(600);
    });
    expect(ws1.readyState).toBe(MockWebSocket.OPEN);

    // Simulate connection drop -> client enters reconnect backoff
    act(() => {
      ws1.simulateClose();
    });
    expect(container.querySelector('.refast-app')).toHaveAttribute('data-connected', 'false');

    // User clicks button while disconnected -> callback is buffered in EventManager queue
    fireEvent.click(screen.getByRole('button', { name: 'Send Queued' }));

    // Advance past reconnect delay (base 3000ms * 0.75 = 2250ms) -> ws2 created
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });
    expect(MockWebSocket.instances).toHaveLength(2);
    const ws2 = MockWebSocket.instances[1];

    // Reopen ws2 -> queued callback flushes automatically
    act(() => {
      ws2.simulateOpen();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });

    const flushedCallbacks = parseSentMessages(ws2).filter((m) => m.type === 'callback');
    expect(flushedCallbacks).toHaveLength(1);
    expect(flushedCallbacks[0]).toMatchObject({
      type: 'callback',
      callbackId: 'queued_cb',
      data: { n: 1 },
    });

    // Server sends page_render on reconnect -> diffAndMerge preserves stable node & updates explicit IDs
    act(() => {
      ws2.simulateMessage({
        type: 'page_render',
        component: {
          type: 'Container',
          id: 'root-box',
          props: {},
          children: [
            { type: 'Text', id: 'stable-node', props: {}, children: ['Stable'] },
            { type: 'Text', id: 'new-server-id', props: {}, children: ['After Reconnect'] },
            {
              type: 'Button',
              id: 'queued-btn',
              props: { on_click: { callbackId: 'queued_cb', boundArgs: { n: 1 } } },
              children: ['Send Queued'],
            },
          ],
        },
      });
    });

    expect(screen.getByText('Stable')).toBeInTheDocument();
    expect(screen.getByText('After Reconnect')).toBeInTheDocument();
    const updatedNode = screen.getByText('After Reconnect');
    expect(updatedNode).toHaveAttribute('data-refast-id', 'new-server-id');

    unmount();
  });

  it('4b. useWebSocket buffers send() while CONNECTING, flushes on open, and clean disconnect() stops reconnects', async () => {
    vi.useFakeTimers();

    const { result, unmount } = renderHook(() =>
      useWebSocket({
        url: 'ws://localhost/ws',
        reconnect: true,
        reconnectInterval: 1000,
        maxReconnectAttempts: 5,
      })
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });

    expect(MockWebSocket.instances).toHaveLength(1);
    const ws = MockWebSocket.instances[0];
    expect(ws.readyState).toBe(MockWebSocket.CONNECTING);

    // Send while CONNECTING -> queued, returns false
    let sentImmediately = true;
    act(() => {
      sentImmediately = result.current.send({ type: 'event', eventType: 'early', data: { v: 1 } });
    });
    expect(sentImmediately).toBe(false);
    expect(ws.sent).toHaveLength(0);

    // Open socket -> queued message flushes
    act(() => {
      ws.simulateOpen();
    });
    expect(ws.sent).toHaveLength(1);
    expect(JSON.parse(ws.sent[0])).toEqual({
      type: 'event',
      eventType: 'early',
      data: { v: 1 },
    });

    // Explicit disconnect() -> never triggers reconnects even after long wait
    act(() => {
      result.current.disconnect();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60000);
    });
    expect(MockWebSocket.instances).toHaveLength(1);
    expect(result.current.isConnected).toBe(false);

    unmount();
  });

  // =========================================================================
  // 5. Error Boundary Isolation & Recovery
  // =========================================================================
  it('5a. ComponentErrorBoundary isolates malformed chart props & throwing components and resets on valid update', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});

    const ExplodingWidget = ({ crash }: { crash?: boolean }) => {
      if (crash) throw new Error('Exploding widget error');
      return <div data-testid="recovered-widget">Widget Recovered</div>;
    };
    componentRegistry.register('ExplodingWidget', ExplodingWidget);

    render(<RefastApp wsUrl="ws://localhost/ws" />);
    const ws = await bootAppWithSocket();

    // Preload charts chunk so BarChart / XAxis are resolved synchronously before render
    await componentRegistry.preloadChunk('charts');

    // Render sibling healthy Text + malformed BarChart (non-array children triggers TypeError in buildChartElement)
    // + throwing ExplodingWidget
    act(() => {
      ws.simulateMessage({
        type: 'page_render',
        component: {
          type: 'Container',
          id: 'err-root',
          props: {},
          children: [
            { type: 'Text', id: 'healthy-sibling', props: {}, children: ['Sibling Intact'] },
            {
              type: 'BarChart',
              id: 'bad-chart',
              props: { data: [] },
              children: [
                {
                  type: 'XAxis',
                  id: 'bad-xaxis',
                  props: {},
                  // Malformed non-array children causes buildChartElement to throw
                  children: 123 as unknown as ComponentTree[],
                },
              ],
            },
            {
              type: 'ExplodingWidget',
              id: 'bad-widget',
              props: { crash: true },
              children: [],
            },
          ],
        },
      });
    });

    // Sibling UI still renders normally while failing subtrees are isolated
    expect(screen.getByText('Sibling Intact')).toBeInTheDocument();
    expect(document.querySelector('[data-refast-error="BarChart"]')).not.toBeNull();
    expect(document.querySelector('[data-refast-error="ExplodingWidget"]')).not.toBeNull();

    // Also verify ComponentErrorBoundary catches errors thrown inside transformProps
    const badTransformTree = {
      type: 'Text',
      id: 'bad-transform',
      props: Object.defineProperty({}, 'bomb', {
        enumerable: true,
        get() {
          throw new Error('transformProps failure');
        },
      }),
      children: ['unreachable'],
    } as ComponentTree;

    const { container: isolatedContainer, unmount: unmountIsolated } = render(
      <ComponentRenderer tree={badTransformTree} />
    );
    expect(isolatedContainer.querySelector('[data-refast-error="Text"]')).not.toBeNull();
    unmountIsolated();

    // Server sends valid replacement update -> ComponentErrorBoundary resets automatically
    act(() => {
      ws.simulateMessage({
        type: 'update',
        componentUpdates: [
          {
            targetId: 'bad-chart',
            operation: 'replace',
            component: {
              type: 'Text',
              id: 'bad-chart',
              props: {},
              children: ['Chart Replaced Safely'],
            },
          },
          {
            targetId: 'bad-widget',
            operation: 'update_props',
            props: { crash: false },
          },
        ],
      });
    });

    expect(screen.getByText('Chart Replaced Safely')).toBeInTheDocument();
    expect(screen.getByTestId('recovered-widget')).toHaveTextContent('Widget Recovered');
    expect(document.querySelector('[data-refast-error]')).toBeNull();
  });

  it('5b. AppErrorBoundary renders recoverable fallback UI with Try Again button', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    let shouldThrow = true;

    function CrashAtRoot(): React.ReactElement {
      if (shouldThrow) {
        throw new Error('Fatal root crash');
      }
      return <div>App Back Online</div>;
    }

    render(
      <AppErrorBoundary>
        <CrashAtRoot />
      </AppErrorBoundary>
    );

    const alert = screen.getByRole('alert');
    expect(alert).toHaveAttribute('data-refast-app-error', 'true');
    expect(screen.getByText('Something went wrong')).toBeInTheDocument();
    expect(screen.getByText('Fatal root crash')).toBeInTheDocument();

    shouldThrow = false;
    fireEvent.click(screen.getByRole('button', { name: 'Try Again' }));
    expect(screen.getByText('App Back Online')).toBeInTheDocument();
  });

  // =========================================================================
  // 6. End-to-End Adversarial Security Through Live <App />
  // =========================================================================
  it('6. neutralizes XSS Markdown, unsafe bound_method_call, javascript: navigate, CSS theme breakout, and __proto__ pollution', async () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const openSpy = vi.spyOn(window, 'open').mockImplementation(() => null);

    render(<RefastApp wsUrl="ws://localhost/ws" />);
    const ws = await bootAppWithSocket();

    // Render Markdown with allow_html: false + XSS payload + target Input + target div
    act(() => {
      ws.simulateMessage({
        type: 'page_render',
        component: {
          type: 'Container',
          id: 'sec-root',
          props: {},
          children: [
            {
              type: 'Markdown',
              id: 'xss-md',
              props: {
                allow_html: false,
                content:
                  '<input><svg onload="window.__pwn=1"><Iframe srcdoc="<script>window.__pwn=2</script>">',
              },
              children: [],
            },
            {
              type: 'Container',
              id: 'victim-box',
              props: {},
              children: ['Safe Box Content'],
            },
            {
              type: 'Input',
              id: 'focus-target',
              props: { placeholder: 'Focus target' },
              children: [],
            },
            {
              type: 'Text',
              id: 'proto-target',
              props: { title: 'Initial Title' },
              children: ['Proto Safe'],
            },
          ],
        },
      });
    });

    const mdEl = await screen.findByTestId('mocked-react-markdown');

    // (a) Markdown XSS checks: no <script>, no onload, no unsandboxed <iframe>, no attacker <svg>
    expect(mdEl.querySelector('input')).toBeNull();
    expect(mdEl.querySelector('svg[onload]')).toBeNull();
    expect(mdEl.querySelector('iframe')).toBeNull();
    expect(mdEl.querySelector('script')).toBeNull();
    expect(document.querySelector('script')).toBeNull();
    expect(document.querySelector('svg[onload]')).toBeNull();
    expect(document.querySelector('[onload]')).toBeNull();
    expect(document.querySelector('iframe')).toBeNull();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((window as any).__pwn).toBeUndefined();

    // Direct <Iframe> safety check: always sandboxed, blocks srcdoc when sandbox=""
    const { container: iframeContainer } = render(
      <>
        <Iframe title="default-sandbox" srcdoc="<script>window.__pwn=2</script>" />
        <Iframe title="empty-sandbox" sandbox="" srcdoc="<script>window.__pwn=2</script>" />
      </>
    );
    const defaultIframe = iframeContainer.querySelector('iframe[title="default-sandbox"]');
    const emptySandboxIframe = iframeContainer.querySelector('iframe[title="empty-sandbox"]');
    expect(defaultIframe).toHaveAttribute('sandbox', 'allow-scripts');
    expect(emptySandboxIframe).not.toHaveAttribute('srcdoc');

    // (b) bound_method_call: insertAdjacentHTML blocked; focus allowed
    const victimBox = document.getElementById('victim-box')!;
    const beforeHtml = victimBox.innerHTML;
    act(() => {
      ws.simulateMessage({
        type: 'bound_method_call',
        targetId: 'victim-box',
        methodName: 'insertAdjacentHTML',
        args: ['beforeend', '<img src=x onerror="window.__pwn=3">'],
      });
    });
    expect(victimBox.innerHTML).toBe(beforeHtml);
    expect(document.querySelector('img')).toBeNull();

    const focusInput = document.getElementById('focus-target') as HTMLInputElement;
    const focusSpy = vi.spyOn(focusInput, 'focus');
    act(() => {
      ws.simulateMessage({
        type: 'bound_method_call',
        targetId: 'focus-target',
        methodName: 'focus',
      });
    });
    expect(focusSpy).toHaveBeenCalledTimes(1);

    // (c) navigate with redirect: true, path: "javascript:alert(1)" -> blocked
    const hrefBefore = window.location.href;
    act(() => {
      ws.simulateMessage({
        type: 'navigate',
        redirect: true,
        path: 'javascript:alert(1)',
      });
      ws.simulateMessage({
        type: 'navigate',
        redirect: true,
        target: '_blank',
        path: 'javascript:alert(1)',
      });
    });
    expect(window.location.href).toBe(hrefBefore);
    expect(openSpy).not.toHaveBeenCalled();
    expect(warnSpy).toHaveBeenCalledWith(
      '[Refast] Blocked unsafe redirect URL:',
      'javascript:alert(1)'
    );

    // (d) theme_update with CSS breakout -> blocked
    act(() => {
      ws.simulateMessage({
        type: 'theme_update',
        theme: {
          light: {
            '--primary': '1px; } body { background: red; }',
          },
          radius: '1px; } body { background: red; }',
        },
      });
    });
    const runtimeStyle = document.querySelector('style[data-refast-theme-runtime]');
    const cssText = runtimeStyle?.textContent || '';
    expect(cssText).not.toContain('background: red');
    expect(cssText).not.toContain('1px; }');

    // (e) update_props with raw JSON __proto__ pollution payload -> Object.prototype unpolluted
    act(() => {
      ws.simulateMessage(
        '{"type":"update","targetId":"proto-target","operation":"update_props","props":{"__proto__":{"polluted":true},"constructor":{"prototype":{"polluted":true}},"title":"Safe After Attack"}}'
      );
    });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(({} as any).polluted).toBeUndefined();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((Object.prototype as any).polluted).toBeUndefined();
    expect(screen.getByText('Proto Safe')).toHaveAttribute('title', 'Safe After Attack');
  });
});
