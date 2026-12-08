import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import {
  useStateManager,
  findComponent,
  getComponentPath,
  applyUpdate,
  applyUpdates,
  diffAndMerge,
  deepEqual,
  propsEqual,
  sanitizeNavigationUrl,
  PendingUpdate,
} from '../StateManager';
import { PropStore, propStore } from '../PropStore';
import { PersistentStateManager } from '../PersistentStateManager';
import { refastBus } from '../../utils/eventBus';
import { ComponentTree, UpdateMessage } from '../../types';

describe('useStateManager', () => {
  it('initializes with null tree', () => {
    const { result } = renderHook(() => useStateManager());
    expect(result.current.componentTree).toBeNull();
    expect(result.current.appState).toEqual({});
  });

  it('initializes with provided tree', () => {
    const initialTree: ComponentTree = {
      type: 'Container',
      id: 'root',
      props: {},
      children: [],
    };
    const { result } = renderHook(() => useStateManager(initialTree));
    expect(result.current.componentTree).toEqual(initialTree);
  });

  it('updates component tree', () => {
    const { result } = renderHook(() => useStateManager());
    const newTree: ComponentTree = {
      type: 'Container',
      id: 'new-root',
      props: {},
      children: [],
    };

    act(() => {
      result.current.setComponentTree(newTree);
    });

    expect(result.current.componentTree).toEqual(newTree);
  });

  it('updates app state', () => {
    const { result } = renderHook(() => useStateManager());

    act(() => {
      result.current.setAppState({ count: 1 });
    });

    expect(result.current.appState).toEqual({ count: 1 });

    act(() => {
      result.current.setAppState({ name: 'test' });
    });

    expect(result.current.appState).toEqual({ count: 1, name: 'test' });
  });

  it('gets app state value', () => {
    const { result } = renderHook(() => useStateManager());

    act(() => {
      result.current.setAppState({ count: 42 });
    });

    expect(result.current.getAppState('count')).toBe(42);
    expect(result.current.getAppState('missing', 'default')).toBe('default');
  });

  it('handles update message - state_update', () => {
    const { result } = renderHook(() => useStateManager());

    const message: UpdateMessage = {
      type: 'state_update',
      state: { counter: 10 },
    };

    act(() => {
      result.current.handleUpdate(message);
    });

    expect(result.current.appState).toEqual({ counter: 10 });
  });
});

describe('findComponent', () => {
  const tree: ComponentTree = {
    type: 'Container',
    id: 'root',
    props: {},
    children: [
      {
        type: 'Row',
        id: 'row-1',
        props: {},
        children: [
          {
            type: 'Button',
            id: 'btn-1',
            props: {},
            children: ['Click'],
          },
        ],
      },
    ],
  };

  it('finds root component', () => {
    const result = findComponent(tree, 'root');
    expect(result?.id).toBe('root');
  });

  it('finds nested component', () => {
    const result = findComponent(tree, 'btn-1');
    expect(result?.id).toBe('btn-1');
  });

  it('returns null for non-existent component', () => {
    const result = findComponent(tree, 'non-existent');
    expect(result).toBeNull();
  });
});

describe('getComponentPath', () => {
  const tree: ComponentTree = {
    type: 'Container',
    id: 'root',
    props: {},
    children: [
      {
        type: 'Row',
        id: 'row-1',
        props: {},
        children: [
          {
            type: 'Button',
            id: 'btn-1',
            props: {},
            children: [],
          },
        ],
      },
    ],
  };

  it('gets path to root', () => {
    const path = getComponentPath(tree, 'root');
    expect(path).toEqual(['root']);
  });

  it('gets path to nested component', () => {
    const path = getComponentPath(tree, 'btn-1');
    expect(path).toEqual(['root', 'row-1', 'btn-1']);
  });

  it('returns null for non-existent component', () => {
    const path = getComponentPath(tree, 'non-existent');
    expect(path).toBeNull();
  });
});

describe('applyUpdate reference preservation', () => {
  const makeTree = (): ComponentTree => ({
    type: 'Container',
    id: 'root',
    props: {},
    children: [
      {
        type: 'Card',
        id: 'chart-a',
        props: { data: [1, 2, 3] },
        children: [],
      },
      {
        type: 'Card',
        id: 'chart-b',
        props: { data: [4, 5, 6] },
        children: [],
      },
    ],
  });

  it('preserves untouched sibling references for update_props', () => {
    const tree = makeTree();
    const firstChild = tree.children![0] as ComponentTree;
    const secondChild = tree.children![1] as ComponentTree;

    const updated = applyUpdate(
      tree,
      'chart-a',
      { type: '', id: '', props: { data: [7, 8, 9] }, children: [] } as ComponentTree,
      'update_props'
    );

    expect(updated).not.toBe(tree);
    expect(updated.children![0]).not.toBe(firstChild);
    expect(updated.children![1]).toBe(secondChild);
  });

  it('returns original tree reference when target is not found', () => {
    const tree = makeTree();
    const updated = applyUpdate(
      tree,
      'missing-id',
      { type: '', id: '', props: { data: [9] }, children: [] } as ComponentTree,
      'update_props'
    );

    expect(updated).toBe(tree);
  });
});

describe('HIGH-14: StateManager tree-patching & corruption fixes', () => {
  afterEach(() => {
    propStore.clear();
  });

  it('applies duplicate targetId updates in a single componentUpdates batch sequentially (streaming append_prop)', () => {
    const initialTree: ComponentTree = {
      type: 'Container',
      id: 'root',
      props: {},
      children: [
        {
          type: 'Markdown',
          id: 'stream-box',
          props: { content: 'Hello' },
          children: [],
        },
      ],
    };

    const { result } = renderHook(() => useStateManager(initialTree));

    act(() => {
      result.current.handleUpdate({
        type: 'update',
        componentUpdates: [
          { targetId: 'stream-box', operation: 'append_prop', propName: 'content', value: ', ' },
          { targetId: 'stream-box', operation: 'append_prop', propName: 'content', value: 'world' },
          { targetId: 'stream-box', operation: 'append_prop', propName: 'content', value: '!' },
        ],
      });
    });

    const node = findComponent(result.current.componentTree!, 'stream-box');
    expect(node?.props.content).toBe('Hello, world!');
  });

  it('defers propStore.set and force-value-sync out of React setState updaters (StrictMode safe)', () => {
    const initialTree: ComponentTree = {
      type: 'Input',
      id: 'email-input',
      props: {
        value: 'old@example.com',
        on_change: { saveProp: 'email' },
      },
      children: [],
    };

    const forceSyncEvents: Array<{ targetId: string; value: unknown }> = [];
    const unsubBus = refastBus.on('refast:force-value-sync', (payload) => {
      forceSyncEvents.push(payload);
    });

    const propEvents: Array<[string, unknown]> = [];
    const unsubProp = propStore.subscribe((key, val) => {
      propEvents.push([key, val]);
    });

    const wrapper = ({ children }: { children: React.ReactNode }) =>
      React.createElement(React.StrictMode, null, children);

    const { result } = renderHook(() => useStateManager(initialTree), { wrapper });

    act(() => {
      result.current.handleUpdate({
        type: 'update',
        componentUpdates: [
          {
            targetId: 'email-input',
            operation: 'update_props',
            props: { value: 'new@example.com' },
          },
        ],
      });
    });

    unsubBus();
    unsubProp();

    expect(propStore.get('email')).toBe('new@example.com');
    // Fired once on commit, never duplicated by StrictMode double-invocation of setState updater
    expect(propEvents).toEqual([['email', 'new@example.com']]);
    expect(forceSyncEvents).toEqual([{ targetId: 'email-input', value: 'new@example.com' }]);
  });

  it('diffAndMerge never overwrites differing explicit server IDs', () => {
    const oldTree: ComponentTree = {
      type: 'Container',
      id: 'root',
      props: {},
      children: [
        { type: 'Input', id: 'server-id-1', props: { value: 'a' }, children: [] },
        { type: 'Input', id: 'server-id-2', props: { value: 'b' }, children: [] },
      ],
    };

    const newTree: ComponentTree = {
      type: 'Container',
      id: 'root',
      props: {},
      children: [
        { type: 'Input', id: 'server-id-3', props: { value: 'c' }, children: [] },
        { type: 'Input', id: 'server-id-1', props: { value: 'a' }, children: [] },
      ],
    };

    const { tree: merged, changed } = diffAndMerge(oldTree, newTree);
    expect(changed).toBe(true);
    expect((merged.children![0] as ComponentTree).id).toBe('server-id-3');
    expect((merged.children![1] as ComponentTree).id).toBe('server-id-1');
    // Unchanged moved child keeps its exact reference
    expect(merged.children![1]).toBe(oldTree.children![0]);
  });

  it('applyUpdates does not recurse into newly replaced subtrees after replace or update_children', () => {
    const oldTree: ComponentTree = {
      type: 'Container',
      id: 'root',
      props: {
        // Large prop payload that should NOT be scanned once target is resolved
        meta: { nested: { value: 123 } },
      },
      children: [
        {
          type: 'Card',
          id: 'panel',
          props: {},
          children: [{ type: 'Text', id: 'child-1', props: { text: 'old' }, children: [] }],
        },
      ],
    };

    const replacementPanel: ComponentTree = {
      type: 'Card',
      id: 'panel',
      props: {},
      children: [{ type: 'Text', id: 'child-1', props: { text: 'fresh' }, children: [] }],
    };

    const updates = new Map<string, PendingUpdate[]>([
      ['panel', [{ operation: 'replace', update: replacementPanel }]],
      ['child-1', [{ operation: 'update_props', update: { type: '', id: '', props: { text: 'stale' }, children: [] } }]],
    ]);

    const updated = applyUpdates(oldTree, updates);
    const panel = findComponent(updated, 'panel');
    expect((panel?.children?.[0] as ComponentTree).props.text).toBe('fresh');
  });

  it('deepEqual and propsEqual are cycle-safe and key-order-independent', () => {
    expect(propsEqual({ a: 1, b: { x: 10, y: 20 } }, { b: { y: 20, x: 10 }, a: 1 })).toBe(true);
    expect(propsEqual({ a: 1, b: 2 }, { a: 1, b: 3 })).toBe(false);

    const cyclicA: Record<string, unknown> = { name: 'node' };
    cyclicA.self = cyclicA;
    const cyclicB: Record<string, unknown> = { name: 'node' };
    cyclicB.self = cyclicB;
    const cyclicC: Record<string, unknown> = { name: 'other' };
    cyclicC.self = cyclicC;

    expect(() => deepEqual(cyclicA, cyclicB)).not.toThrow();
    expect(deepEqual(cyclicA, cyclicB)).toBe(true);
    expect(deepEqual(cyclicA, cyclicC)).toBe(false);
  });
});

describe('HIGH-10: Navigation URL validation & security', () => {
  beforeEach(() => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('rejects javascript:, vbscript:, data: schemes and control-char obfuscation', () => {
    expect(sanitizeNavigationUrl('javascript:alert(1)', true)).toBeNull();
    expect(sanitizeNavigationUrl('JavaScript:alert(1)', true)).toBeNull();
    expect(sanitizeNavigationUrl('java\tscript:alert(1)', true)).toBeNull();
    expect(sanitizeNavigationUrl('vbscript:msgbox(1)', true)).toBeNull();
    expect(sanitizeNavigationUrl('data:text/html,<script>alert(1)</script>', true)).toBeNull();
    expect(sanitizeNavigationUrl('//evil.com/phish', false)).toBeNull();
    expect(sanitizeNavigationUrl('https://evil.com/phish', false)).toBeNull();

    expect(sanitizeNavigationUrl('/dashboard?tab=1', false)).toBe('/dashboard?tab=1');
    expect(sanitizeNavigationUrl('#section-2', false)).toBe('#section-2');
    expect(sanitizeNavigationUrl('https://example.com/docs', true)).toBe('https://example.com/docs');
  });

  it('blocks unsafe navigate URLs and enforces noopener,noreferrer on window.open', () => {
    const openSpy = vi.spyOn(window, 'open').mockImplementation(() => null);
    const pushStateSpy = vi.spyOn(window.history, 'pushState');

    const { result } = renderHook(() => useStateManager());

    act(() => {
      result.current.handleUpdate({
        type: 'navigate',
        path: 'javascript:alert(1)',
        redirect: true,
        target: '_blank',
      });
    });
    expect(openSpy).not.toHaveBeenCalled();

    act(() => {
      result.current.handleUpdate({
        type: 'navigate',
        path: 'https://example.com/safe',
        redirect: true,
        target: '_blank',
      });
    });
    expect(openSpy).toHaveBeenCalledWith('https://example.com/safe', '_blank', 'noopener,noreferrer');

    act(() => {
      result.current.handleUpdate({
        type: 'navigate',
        path: 'https://evil.example.com/cross-origin',
        redirect: false,
      });
    });
    expect(pushStateSpy).not.toHaveBeenCalled();

    // Verify pushState errors are caught cleanly
    pushStateSpy.mockImplementationOnce(() => {
      throw new DOMException('SecurityError');
    });
    expect(() => {
      act(() => {
        result.current.handleUpdate({
          type: 'navigate',
          path: '/same-origin-path',
          redirect: false,
        });
      });
    }).not.toThrow();
  });
});

describe('HIGH-11 & LOW-01: Prototype pollution defense & PropStore.clear()', () => {
  it('blocks __proto__, constructor, prototype in StateManager and uses hasOwn in getAppState', () => {
    const initialTree: ComponentTree = {
      type: 'Container',
      id: 'root',
      props: { label: 'ok' },
      children: [],
    };
    const { result } = renderHook(() => useStateManager(initialTree));

    const malicious = JSON.parse('{"__proto__":{"polluted":true},"constructor":{"bad":1},"prototype":{"bad":2},"safe":"yes"}');

    act(() => {
      result.current.setAppState(malicious);
      result.current.handleUpdate({
        type: 'update',
        targetId: 'root',
        operation: 'update_props',
        props: malicious,
      });
      result.current.handleUpdate({
        type: 'update',
        targetId: 'root',
        operation: 'append_prop',
        propName: '__proto__',
        value: 'evil',
      });
    });

    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
    expect(result.current.getAppState('safe')).toBe('yes');
    expect(result.current.getAppState('toString', 'fallback')).toBe('fallback');
    expect(result.current.getAppState('constructor', 'fallback')).toBe('fallback');
    expect(Object.prototype.hasOwnProperty.call(result.current.componentTree!.props, 'constructor')).toBe(false);
    expect(result.current.componentTree!.props.safe).toBe('yes');
  });

  it('PropStore blocks forbidden keys and notifies listeners on clear()', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    const store = new PropStore();
    const events: Array<[string, unknown]> = [];
    store.subscribe((k, v) => events.push([k, v]));

    store.set('__proto__', { polluted: true });
    store.set('constructor', 'bad');
    store.set('prototype', 'bad');
    store.set('email', 'a@b.com');
    store.set('name', 'Alice');

    expect(store.getAll()).toEqual({ email: 'a@b.com', name: 'Alice' });
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();

    events.length = 0;
    store.clear();

    expect(store.getAll()).toEqual({});
    expect(events).toEqual([
      ['email', undefined],
      ['name', undefined],
    ]);
    vi.restoreAllMocks();
  });
});

describe('HIGH-12: PersistentStateManager Web Storage resilience', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('survives SecurityError when localStorage/sessionStorage getters throw (sandboxed iframe)', () => {
    const origLocal = Object.getOwnPropertyDescriptor(window, 'localStorage');
    const origSession = Object.getOwnPropertyDescriptor(window, 'sessionStorage');

    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      get() {
        throw new DOMException('Blocked in sandboxed iframe', 'SecurityError');
      },
    });
    Object.defineProperty(window, 'sessionStorage', {
      configurable: true,
      get() {
        throw new DOMException('Blocked in sandboxed iframe', 'SecurityError');
      },
    });

    try {
      const manager = new PersistentStateManager();
      const sent: string[] = [];
      const fakeWs = {
        readyState: WebSocket.OPEN,
        send: (data: string) => sent.push(data),
        addEventListener: vi.fn(),
      } as unknown as WebSocket;

      expect(() => manager.setWebSocket(fakeWs)).not.toThrow();
      expect(sent.length).toBe(1);
      expect(JSON.parse(sent[0]).type).toBe('store_init');

      expect(() =>
        manager.handleUpdates([
          { storageType: 'local', operation: 'set', key: 'theme', value: 'dark' },
          { storageType: 'session', operation: 'set', key: 'step', value: 2 },
        ])
      ).not.toThrow();

      expect(manager.get('local', 'theme')).toBe('dark');
      expect(manager.get('session', 'step')).toBe('2');
      expect(manager.getAll('local')).toEqual({ theme: 'dark' });

      expect(() => manager.resyncStore()).not.toThrow();
      expect(JSON.parse(sent[1])).toEqual({
        type: 'store_sync',
        data: { local: { theme: 'dark' }, session: { step: '2' } },
      });

      manager.handleUpdates([{ storageType: 'local', operation: 'clear', key: null }]);
      expect(manager.getAll('local')).toEqual({});
    } finally {
      if (origLocal) Object.defineProperty(window, 'localStorage', origLocal);
      if (origSession) Object.defineProperty(window, 'sessionStorage', origSession);
    }
  });

  it('falls back to in-memory Map on QuotaExceededError', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Quota exceeded', 'QuotaExceededError');
    });

    const manager = new PersistentStateManager();
    expect(() =>
      manager.handleUpdates([
        { storageType: 'local', operation: 'set', key: 'big', value: 'payload' },
      ])
    ).not.toThrow();

    expect(manager.get('local', 'big')).toBe('payload');
    expect(manager.getAll('local').big).toBe('payload');
  });
});
