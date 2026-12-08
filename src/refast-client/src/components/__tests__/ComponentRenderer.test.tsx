import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { ComponentRenderer } from '../ComponentRenderer';
import { componentRegistry } from '../registry';
import { ToastManager, toast } from '../ToastManager';
import DebugPanel, { JsonValue } from '../DebugPanel';
import { refastBus } from '../../utils/eventBus';
import { ComponentTree, UpdateMessage } from '../../types';

const mockUpdateListeners = new Set<(msg: UpdateMessage) => void>();
const mockInvokeCallback = vi.fn();

vi.mock('../../events/EventManager', () => ({
  useEventManager: () => ({
    invokeCallback: mockInvokeCallback,
    emitEvent: vi.fn(),
    subscribe: vi.fn(),
    unsubscribe: vi.fn(),
    onUpdate: (handler: (msg: UpdateMessage) => void) => {
      mockUpdateListeners.add(handler);
      return () => mockUpdateListeners.delete(handler);
    },
    registerMessageHandler: vi.fn(() => vi.fn()),
    websocket: null,
  }),
}));

describe('ComponentRenderer - Unknown components & DOM clobbering defense', () => {
  const unknownTree = {
    type: 'NonExistentSuperWidget',
    id: 'missing_widget_id',
    props: { title: 'Unsupported Widget' },
  };

  beforeEach(() => {
    vi.stubGlobal('__REFAST_DEBUG__', undefined);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders nothing (null) when debug is false', () => {
    window.__REFAST_DEBUG__ = false;
    const { container } = render(<ComponentRenderer tree={unknownTree} />);
    expect(container.firstChild).toBeNull();
  });

  it('renders nothing (null) when debug is undefined/falsy', () => {
    const { container } = render(<ComponentRenderer tree={unknownTree} />);
    expect(container.firstChild).toBeNull();
  });

  it('blocks DOM clobbering when window.__REFAST_DEBUG__ is a truthy non-boolean (e.g. HTMLElement)', () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (window as any).__REFAST_DEBUG__ = document.createElement('div');
    const { container } = render(<ComponentRenderer tree={unknownTree} />);
    expect(container.firstChild).toBeNull();
  });

  it('renders inline popover trigger when debug is strictly true', () => {
    window.__REFAST_DEBUG__ = true;
    render(<ComponentRenderer tree={unknownTree} />);

    const trigger = screen.getByText('Unknown: NonExistentSuperWidget');
    expect(trigger).toBeInTheDocument();
    expect(trigger).toHaveAttribute('data-unknown-type', 'NonExistentSuperWidget');
  });
});

describe('HIGH-15: ComponentErrorBoundary coverage & auto-reset', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('catches errors and automatically resets hasError when tree updates', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});

    const SometimesThrows = ({ shouldCrash }: { shouldCrash?: boolean }) => {
      if (shouldCrash) throw new Error('Widget crash');
      return <div>Healthy Widget</div>;
    };
    componentRegistry.register('SometimesThrows', SometimesThrows);

    const brokenTree: ComponentTree = {
      type: 'SometimesThrows',
      id: 'w-1',
      props: { should_crash: true },
      children: [],
    };
    const fixedTree: ComponentTree = {
      type: 'SometimesThrows',
      id: 'w-1',
      props: { should_crash: false },
      children: [],
    };

    const { rerender, container } = render(<ComponentRenderer tree={brokenTree} />);
    expect(container.querySelector('[data-refast-error="SometimesThrows"]')).not.toBeNull();

    rerender(<ComponentRenderer tree={fixedTree} />);
    expect(screen.getByText('Healthy Widget')).toBeInTheDocument();
    expect(container.querySelector('[data-refast-error="SometimesThrows"]')).toBeNull();
  });

  it('uses a single shared extension store (O(1) window listeners for N components)', () => {
    const SimpleLeaf = ({ label }: { label?: string }) => <span>{label}</span>;
    componentRegistry.register('SimpleLeaf', SimpleLeaf);

    const addSpy = vi.spyOn(window, 'addEventListener');

    const children: ComponentTree[] = Array.from({ length: 15 }, (_, i) => ({
      type: 'SimpleLeaf',
      id: `leaf-${i}`,
      props: { label: `item-${i}` },
      children: [],
    }));
    const tree: ComponentTree = {
      type: 'Container',
      id: 'many-root',
      props: {},
      children,
    };
    componentRegistry.register('Container', ({ children: c }: { children?: React.ReactNode }) => (
      <div>{c}</div>
    ));

    const { unmount } = render(<ComponentRenderer tree={tree} />);

    const extensionListenersAdded = addSpy.mock.calls.filter(
      ([eventName]) =>
        eventName === 'refast:extensions-ready' || eventName === 'refast:extension-loaded'
    );
    // Exactly 2 shared listeners regardless of 16 mounted ComponentObjectRenderers!
    expect(extensionListenersAdded.length).toBe(2);

    unmount();
    vi.restoreAllMocks();
  });
});

describe('HIGH-15: ToastManager action/cancel schema & batched componentUpdates', () => {
  beforeEach(() => {
    mockInvokeCallback.mockClear();
    mockUpdateListeners.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('supports both callback_id and callback on action/cancel without crashing assertNever', () => {
    const toastSpy = vi.spyOn(toast, 'success').mockImplementation(() => 'toast-1');
    render(<ToastManager />);

    act(() => {
      refastBus.emit('refast:toast', {
        message: 'Saved!',
        variant: 'success',
        // Legacy callback_id shape (previously crashed assertNever)
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        action: { label: 'Undo', callback_id: 'cb_undo' } as any,
        cancel: {
          label: 'Dismiss',
          callback: { callbackId: 'cb_cancel', boundArgs: { reason: 'user' } },
        },
      });
    });

    expect(toastSpy).toHaveBeenCalledTimes(1);
    const options = toastSpy.mock.calls[0][1] as {
      action?: { label: string; onClick: () => void };
      cancel?: { label: string; onClick: () => void };
    };
    expect(options.action?.label).toBe('Undo');
    options.action?.onClick();
    expect(mockInvokeCallback).toHaveBeenCalledWith('cb_undo', {}, {});

    expect(options.cancel?.label).toBe('Dismiss');
    options.cancel?.onClick();
    expect(mockInvokeCallback).toHaveBeenCalledWith('cb_cancel', { reason: 'user' }, {});
  });

  it('handles batched componentUpdates inside DynamicToastContent', () => {
    const ToastBox = ({ text }: { text?: string }) => <div data-testid="toast-box">{text}</div>;
    componentRegistry.register('ToastBox', ToastBox);

    let capturedContent: React.ReactNode = null;
    vi.spyOn(toast, 'info').mockImplementation((content) => {
      capturedContent = content as React.ReactNode;
      return 'toast-dyn';
    });

    render(<ToastManager />);

    act(() => {
      refastBus.emit('refast:toast', {
        variant: 'info',
        component: {
          type: 'ToastBox',
          id: 'dyn-1',
          props: { text: 'Start' },
          children: [],
        },
      });
    });

    render(<>{capturedContent}</>);
    expect(screen.getByTestId('toast-box')).toHaveTextContent('Start');

    // Deliver batched componentUpdates with duplicate targetId append_prop
    act(() => {
      mockUpdateListeners.forEach((listener) =>
        listener({
          type: 'update',
          componentUpdates: [
            { targetId: 'dyn-1', operation: 'append_prop', propName: 'text', value: ' -> Mid' },
            { targetId: 'dyn-1', operation: 'append_prop', propName: 'text', value: ' -> End' },
          ],
        })
      );
    });

    expect(screen.getByTestId('toast-box')).toHaveTextContent('Start -> Mid -> End');
  });
});

describe('MED-06: DebugPanel JsonValue guards & drag listener cleanup', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('JsonValue handles circular references and enforces maxDepth without crashing', () => {
    const circular: Record<string, unknown> = { name: 'loop' };
    circular.self = circular;

    render(<JsonValue value={circular} />);
    expect(screen.getByText('[Circular]')).toBeInTheDocument();

    const deep = { a: { b: { c: { d: 'leaf' } } } };
    const { container } = render(<JsonValue value={deep} maxDepth={2} />);
    expect(container.textContent).toContain('[Object max depth]');
  });

  it('DebugPanel removes document mousemove/mouseup listeners on unmount mid-drag', () => {
    const removeSpy = vi.spyOn(document, 'removeEventListener');
    const { unmount } = render(<DebugPanel />);

    const fab = screen.getByTitle('Open Refast DevTools');
    fireEvent.mouseDown(fab, { button: 0, clientX: 100, clientY: 100 });

    // Unmount while mouse button is still held down (no mouseup fired)
    unmount();

    const removedEvents = removeSpy.mock.calls.map(([eventName]) => eventName);
    expect(removedEvents).toContain('mousemove');
    expect(removedEvents).toContain('mouseup');
  });
});
