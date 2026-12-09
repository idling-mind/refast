import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import { ComponentRenderer, mergeComponentProps } from '../ComponentRenderer';
import { componentRegistry } from '../registry';
import { ToastManager, toast } from '../ToastManager';
import DebugPanel, { JsonValue } from '../DebugPanel';
import { Tooltip } from '../shadcn/data_display';
import { Button } from '../shadcn/button';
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

describe('mergeComponentProps & Tooltip + Button asChild regression (examples/hello.py)', () => {
  beforeEach(() => {
    mockInvokeCallback.mockClear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('mergeComponentProps composes shared event handlers, className, style and preserves child id', () => {
    const order: string[] = [];
    const childClick = vi.fn((arg: string) => order.push(`child:${arg}`));
    const parentClick = vi.fn((arg: string) => order.push(`parent:${arg}`));
    const childOnly = vi.fn();
    const parentOnly = vi.fn();

    const merged = mergeComponentProps(
      {
        id: 'child-btn',
        className: 'btn-primary',
        style: { color: 'red', padding: '4px' },
        onClick: childClick,
        onFocus: childOnly,
        once: 'child-once',
      },
      {
        id: 'parent-trigger-id',
        className: 'radix-trigger',
        style: { backgroundColor: 'blue', padding: '8px' },
        onClick: parentClick,
        onPointerMove: parentOnly,
        once: 'parent-once',
        'data-state': 'closed',
      },
    );

    // Child id is preserved over forwarded id
    expect(merged.id).toBe('child-btn');
    // className is composed
    expect(merged.className).toBe('btn-primary radix-trigger');
    // style objects are merged
    expect(merged.style).toEqual({
      color: 'red',
      padding: '8px',
      backgroundColor: 'blue',
    });
    // Non-event props starting with "on" (lowercase 3rd char) are not treated as event handlers
    expect(merged.once).toBe('parent-once');
    expect(merged['data-state']).toBe('closed');
    // Unshared handlers remain intact
    expect(merged.onFocus).toBe(childOnly);
    expect(merged.onPointerMove).toBe(parentOnly);

    // Shared onClick invokes BOTH child and parent handlers in order with forwarded args
    expect(typeof merged.onClick).toBe('function');
    (merged.onClick as (arg: string) => void)('evt');
    expect(childClick).toHaveBeenCalledWith('evt');
    expect(parentClick).toHaveBeenCalledWith('evt');
    expect(order).toEqual(['child:evt', 'parent:evt']);
  });

  it('invokes BOTH Button Refast callback AND Radix TooltipTrigger click handler when Button is wrapped in Tooltip', () => {
    componentRegistry.register('Tooltip', Tooltip);
    componentRegistry.register('Button', Button);

    const tree: ComponentTree = {
      type: 'Tooltip',
      id: 'hello-tooltip',
      props: { content: 'Click to increment' },
      children: [
        {
          type: 'Button',
          id: 'hello-btn',
          props: {
            class_name: 'hello-btn-class',
            style: { color: 'rgb(255, 0, 0)' },
            on_click: { callbackId: 'cb_increment', boundArgs: { step: 1 } },
          },
          children: ['Increment'],
        },
      ],
    };

    render(<ComponentRenderer tree={tree} />);

    const button = screen.getByRole('button', { name: 'Increment' });
    // Child id, className, style, and Radix trigger data-state attribute are all present
    expect(button).toHaveAttribute('id', 'hello-btn');
    expect(button.className).toContain('hello-btn-class');
    expect(button.style.color).toBe('rgb(255, 0, 0)');
    expect(button).toHaveAttribute('data-state', 'closed');

    // Clicking invokes Button's Refast callback even though Radix TooltipTrigger clones its own onClick onto ComponentRenderer
    fireEvent.click(button);
    expect(mockInvokeCallback).toHaveBeenCalledTimes(1);
    expect(mockInvokeCallback).toHaveBeenCalledWith(
      'cb_increment',
      { step: 1 },
      expect.any(Object),
    );

    // Also verify directly with Radix TooltipPrimitive.Trigger(asChild, onClick=spy)
    // that BOTH Button's Refast callback AND Radix TooltipTrigger's onClick fire on a single click.
    mockInvokeCallback.mockClear();
    const radixClickSpy = vi.fn();
    render(
      <TooltipPrimitive.Provider>
        <TooltipPrimitive.Root>
          <TooltipPrimitive.Trigger asChild onClick={radixClickSpy}>
            <ComponentRenderer
              tree={{
                type: 'Button',
                id: 'radix-btn',
                props: {
                  on_click: { callbackId: 'cb_radix_btn', boundArgs: { source: 'tooltip' } },
                },
                children: ['Radix Trigger Button'],
              }}
            />
          </TooltipPrimitive.Trigger>
        </TooltipPrimitive.Root>
      </TooltipPrimitive.Provider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Radix Trigger Button' }));
    expect(mockInvokeCallback).toHaveBeenCalledTimes(1);
    expect(mockInvokeCallback).toHaveBeenCalledWith(
      'cb_radix_btn',
      { source: 'tooltip' },
      expect.any(Object),
    );
    expect(radixClickSpy).toHaveBeenCalledTimes(1);
  });

  it('preserves child id, composes className/style, and invokes both handlers when an asChild trigger clones props onto ComponentRenderer', () => {
    componentRegistry.register('Button', Button);

    const triggerClickSpy = vi.fn();
    const AsChildTrigger = ({ children }: { children?: React.ReactNode }) => {
      const child = React.Children.toArray(children)[0] as React.ReactElement<any>;
      return React.cloneElement(child, {
        id: 'trigger-override-id',
        className: 'trigger-injected-class',
        style: { borderWidth: '2px' },
        onClick: triggerClickSpy,
        'data-trigger-attached': 'true',
      });
    };
    componentRegistry.register('AsChildTrigger', AsChildTrigger);

    const tree: ComponentTree = {
      type: 'AsChildTrigger',
      id: 'trigger-wrapper',
      props: {},
      children: [
        {
          type: 'Button',
          id: 'my-real-button-id',
          props: {
            class_name: 'my-button-class',
            style: { color: 'rgb(0, 128, 0)' },
            on_click: { callbackId: 'cb_dual_click', boundArgs: {} },
          },
          children: ['Click Me'],
        },
      ],
    };

    render(<ComponentRenderer tree={tree} />);

    const button = screen.getByRole('button', { name: 'Click Me' });
    expect(button).toHaveAttribute('id', 'my-real-button-id');
    expect(button.className).toContain('my-button-class');
    expect(button.className).toContain('trigger-injected-class');
    expect(button.style.color).toBe('rgb(0, 128, 0)');
    expect(button.style.borderWidth).toBe('2px');
    expect(button).toHaveAttribute('data-trigger-attached', 'true');

    fireEvent.click(button);
    expect(mockInvokeCallback).toHaveBeenCalledTimes(1);
    expect(mockInvokeCallback).toHaveBeenCalledWith('cb_dual_click', {}, expect.any(Object));
    expect(triggerClickSpy).toHaveBeenCalledTimes(1);
  });
});
