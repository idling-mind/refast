import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  deepMerge,
  sanitizeUrl,
  isSafeObjectKey,
  getIconSize,
} from '../index';
import {
  createFormatterFunction,
  createFieldGetterFunction,
  isEventHandlerPropKey,
  isFormatterDescriptor,
  transformProps,
  removeNullValues,
} from '../propTransformer';
import {
  createFormatterFunction as directCreateFormatterFunction,
  isFormatterDescriptor as directIsFormatterDescriptor,
} from '../formatterCompiler';
import {
  registerBoundMethods,
  invokeSafeBoundMethod,
  resolveProps,
  createSingleActionExecutor,
  createChainedActionExecutor,
  SAFE_NATIVE_DOM_METHODS,
} from '../actionExecutor';
import { applySaveProp } from '../propStoreUtils';
import { refastJsHelper } from '../refastJsHelper';
import { PropStore } from '../../state/PropStore';
import {
  getCspNonce,
  injectKatexStyles,
  loadKatexPlugins,
  resetKatexLoaderCache,
} from '../../loaders/katex-loader';
import type { ChainedActionRef } from '../../types';

// ============================================================================
// 1. Prototype Pollution Defense (HIGH-11)
// ============================================================================

describe('Prototype pollution defense', () => {
  afterEach(() => {
    // Sanity check: Object.prototype must remain completely clean
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
    expect(({} as Record<string, unknown>).isAdmin).toBeUndefined();
  });

  it('isSafeObjectKey rejects dangerous keys', () => {
    expect(isSafeObjectKey('__proto__')).toBe(false);
    expect(isSafeObjectKey('constructor')).toBe(false);
    expect(isSafeObjectKey('prototype')).toBe(false);
    expect(isSafeObjectKey('normalKey')).toBe(true);
  });

  it('deepMerge ignores __proto__, constructor, and prototype keys', () => {
    const payload = JSON.parse(
      '{"__proto__":{"polluted":true},"constructor":{"prototype":{"isAdmin":true}},"safe":1}',
    );
    const merged = deepMerge({ a: 1 }, payload);

    expect(merged).toEqual({ a: 1, safe: 1 });
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
    expect(({} as Record<string, unknown>).isAdmin).toBeUndefined();
    expect(Object.prototype.hasOwnProperty.call(merged, '__proto__')).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(merged, 'constructor')).toBe(false);
  });

  it('transformProps and removeNullValues strip prototype-polluting keys', () => {
    const raw = JSON.parse(
      '{"__proto__":{"polluted":true},"constructor":"bad","prototype":"bad","label":"ok","empty":null}',
    );
    const transformed = transformProps(raw);

    expect(transformed).toEqual({ label: 'ok' });
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();

    const cleaned = removeNullValues(raw);
    expect(cleaned).toEqual({ label: 'ok' });
  });

  it('createFieldGetterFunction blocks forbidden keys and inherited prototype properties', () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});

    const protoGetter = createFieldGetterFunction('__proto__');
    const ctorGetter = createFieldGetterFunction('constructor');
    const prototypeGetter = createFieldGetterFunction('prototype');
    expect(protoGetter({ name: 'Alice' })).toBe('');
    expect(ctorGetter({ name: 'Alice' })).toBe('');
    expect(prototypeGetter({ name: 'Alice' })).toBe('');
    expect(warnSpy).toHaveBeenCalledTimes(3);

    // Inherited property (not own property) must return ''
    const toStringGetter = createFieldGetterFunction('toString');
    expect(toStringGetter({ name: 'Alice' })).toBe('');

    // Normal own property works
    const nameGetter = createFieldGetterFunction('name');
    expect(nameGetter({ name: 'Alice' })).toBe('Alice');

    warnSpy.mockRestore();
  });

  it('resolveProps skips __proto__, constructor, and prototype (exact and regex)', () => {
    const rawMap = new Map<string, unknown>([
      ['email', 'user@example.com'],
      ['__proto__', { polluted: true }],
      ['constructor', 'evil'],
      ['prototype', 'evil'],
    ]);
    const mockStore = {
      set: (k: string, v: unknown) => { rawMap.set(k, v); },
      get: (k: string) => rawMap.get(k),
      getAll: () => Object.fromEntries(rawMap),
      has: (k: string) => rawMap.has(k),
      keys: () => Array.from(rawMap.keys()),
      delete: (k: string) => rawMap.delete(k),
      clear: () => rawMap.clear(),
      subscribe: () => () => {},
    };

    const resolvedExact = resolveProps(
      ['email', '__proto__', 'constructor', 'prototype'],
      mockStore,
    );
    expect(resolvedExact).toEqual({ email: 'user@example.com' });
    expect(Object.prototype.hasOwnProperty.call(resolvedExact, '__proto__')).toBe(false);

    const resolvedRegex = resolveProps(['.*'], mockStore);
    expect(resolvedRegex).toEqual({ email: 'user@example.com' });
    expect(Object.prototype.hasOwnProperty.call(resolvedRegex, 'constructor')).toBe(false);
  });

  it('applySaveProp ignores forbidden keys and inherited eventData properties', () => {
    const store = new PropStore();
    applySaveProp('__proto__', { value: 'bad' }, store);
    applySaveProp({ toString: 'leaked', value: 'constructor', ok: 'saved' }, { ok: 'yes', value: 'x' }, store);
    expect(store.get('__proto__')).toBeUndefined();
    expect(store.get('leaked')).toBeUndefined();
    expect(store.get('constructor')).toBeUndefined();
    expect(store.get('saved')).toBe('yes');
  });

  it('refastJsHelper.getProp returns undefined for forbidden keys', () => {
    expect(refastJsHelper.getProp('__proto__')).toBeUndefined();
    expect(refastJsHelper.getProp('constructor')).toBeUndefined();
    expect(refastJsHelper.getProp('prototype')).toBeUndefined();
  });

  it('getIconSize ignores inherited prototype properties', () => {
    expect(getIconSize('md')).toBe(16);
    expect(getIconSize('constructor' as never, 20)).toBe(20);
  });
});

// ============================================================================
// 2. Safe Declarative Formatters (CRIT-06 — NO eval / new Function)
// ============================================================================

describe('createFormatterFunction (CRIT-06)', () => {
  it('re-exports formatterCompiler functions cleanly from propTransformer', () => {
    expect(createFormatterFunction).toBe(directCreateFormatterFunction);
    expect(isFormatterDescriptor).toBe(directIsFormatterDescriptor);
  });

  it('supports preset tokens', () => {
    expect(createFormatterFunction('$currency')(1234.5)).toBe(
      new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD' }).format(1234.5),
    );
    expect(createFormatterFunction('$currency:USD')(42)).toBe(
      new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD' }).format(42),
    );
    expect(createFormatterFunction('$currency:EUR')(42)).toBe(
      new Intl.NumberFormat(undefined, { style: 'currency', currency: 'EUR' }).format(42),
    );
    expect(createFormatterFunction('$percent')(0.5)).toBe(
      new Intl.NumberFormat(undefined, { style: 'percent' }).format(0.5),
    );
    expect(createFormatterFunction('$percent:1')(0.256)).toBe(
      new Intl.NumberFormat(undefined, {
        style: 'percent',
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
      }).format(0.256),
    );
    expect(createFormatterFunction('$compact')(1500)).toBe(
      new Intl.NumberFormat(undefined, { notation: 'compact' }).format(1500),
    );
    expect(createFormatterFunction('$integer')(1234.9)).toBe(
      new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(1234.9),
    );
    expect(createFormatterFunction('$fixed:2')(3.14159)).toBe('3.14');
    expect(createFormatterFunction('$number')(1000)).toBe(
      new Intl.NumberFormat(undefined).format(1000),
    );
    expect(createFormatterFunction('$date')('2025-01-15T12:00:00Z')).toContain('2025');
    expect(createFormatterFunction('$datetime')('2025-01-15T12:30:00Z')).toContain('2025');
  });

  it('supports safe brace template strings', () => {
    expect(createFormatterFunction('{value}')(42)).toBe('42');
    expect(createFormatterFunction('${value}')(42)).toBe('$42');
    expect(createFormatterFunction('{value}%')(85)).toBe('85%');
    expect(createFormatterFunction('${value:.2f}')(12.3)).toBe('$12.30');
    expect(createFormatterFunction('{value:,.0f}')(12345.6)).toBe('12,346');
    expect(createFormatterFunction('{value:,.2f}')(1234.5)).toBe('1,234.50');
    expect(createFormatterFunction('{value:.1%}')(0.256)).toBe('25.6%');
    expect(createFormatterFunction('Q{index}')('ignored', 2)).toBe('Q2');
    expect(createFormatterFunction('Q{index + 1}')('ignored', 0)).toBe('Q1');
  });

  it('supports backward-compatible safe simple expressions without eval/new Function', () => {
    expect(createFormatterFunction('`$${value}`')(99)).toBe('$99');
    expect(createFormatterFunction('`${value}%`')(42)).toBe('42%');
    expect(createFormatterFunction('`${value.toFixed(2)}`')(3.1)).toBe('3.10');
    expect(createFormatterFunction('`$${value.toLocaleString()}`')(1200)).toBe(
      `$${(1200).toLocaleString()}`,
    );
    expect(createFormatterFunction('`Q${index + 1}`')('x', 0)).toBe('Q1');
    expect(createFormatterFunction('value.toFixed(1)')(3.14159)).toBe('3.1');
    expect(createFormatterFunction('value.toLocaleString()')(10000)).toBe(
      (10000).toLocaleString(),
    );
    expect(createFormatterFunction("value + '%'")(75)).toBe('75%');
    expect(createFormatterFunction("'$' + value")(50)).toBe('$50');
    expect(createFormatterFunction('value.slice(0, 3)')('January')).toBe('Jan');
    expect(createFormatterFunction('value.toUpperCase()')('jan')).toBe('JAN');
    expect(createFormatterFunction('value.toLowerCase()')('JAN')).toBe('jan');
    expect(createFormatterFunction('value.trim()')('  hello  ')).toBe('hello');
    expect(createFormatterFunction("(value / 1000).toFixed(1) + 'k'")(1500)).toBe('1.5k');
  });

  it('supports structured formatter descriptor objects', () => {
    const fn = createFormatterFunction({
      $formatter: 'currency',
      locale: 'en-US',
      options: { currency: 'USD', maximumFractionDigits: 0 },
      prefix: 'Total: ',
      suffix: ' USD',
    });
    expect(fn(1200)).toBe('Total: $1,200 USD');

    const transformed = transformProps({
      tick_formatter: {
        $formatter: 'percent',
        locale: 'en-US',
        options: { minimumFractionDigits: 1, maximumFractionDigits: 1 },
      },
    });
    expect(typeof transformed.tickFormatter).toBe('function');
    expect((transformed.tickFormatter as (v: unknown) => string)(0.125)).toBe('12.5%');
  });

  it('returns empty string for null or undefined values', () => {
    const fmt = createFormatterFunction('${value:.2f}');
    expect(fmt(null)).toBe('');
    expect(fmt(undefined)).toBe('');
  });

  it('rejects arbitrary JS exploit payloads cleanly and falls back to String(value)', () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const pwned = vi.fn();
    (window as unknown as Record<string, unknown>).__pwned = pwned;

    const payloads = [
      'alert(1)',
      'window.__pwned()',
      'document.cookie',
      '(() => { window.__pwned(); return "x"; })()',
      '(function(){ window.__pwned(); return "x"; })()',
      'value.constructor',
      'value.__proto__',
      'value.constructor.constructor("window.__pwned()")()',
      'value["constructor"]',
      'eval("1+1")',
      'new Function("return 1")()',
      'value = 123',
      'value; alert(1)',
      '`${window.__pwned()}`',
      '`${alert(1)}`',
      '{window.alert(1)}',
      '{value.constructor}',
      'value.replace("a", "b")',
      'globalThis.fetch("https://evil.example")',
    ];

    for (const payload of payloads) {
      const fn = createFormatterFunction(payload);
      expect(fn(42, 0)).toBe('42');
    }

    expect(pwned).not.toHaveBeenCalled();
    expect(warnSpy).toHaveBeenCalled();

    delete (window as unknown as Record<string, unknown>).__pwned;
    warnSpy.mockRestore();
  });
});

// ============================================================================
// 3. Action-ref Prop Key Scoping (CRIT-06)
// ============================================================================

describe('transformProps event-handler key scoping (CRIT-06)', () => {
  it('recognizes valid event handler keys and explicit action/cancel props', () => {
    expect(isEventHandlerPropKey('onClick')).toBe(true);
    expect(isEventHandlerPropKey('on_click')).toBe(true);
    expect(isEventHandlerPropKey('onChange')).toBe(true);
    expect(isEventHandlerPropKey('on_value_change')).toBe(true);
    expect(isEventHandlerPropKey('onTick')).toBe(true);
    expect(isEventHandlerPropKey('onComplete')).toBe(true);
    expect(isEventHandlerPropKey('onOpenChange')).toBe(true);
    expect(isEventHandlerPropKey('action')).toBe(true);
    expect(isEventHandlerPropKey('cancel')).toBe(true);

    // Non-event keys must NOT match
    expect(isEventHandlerPropKey('data')).toBe(false);
    expect(isEventHandlerPropKey('value')).toBe(false);
    expect(isEventHandlerPropKey('online')).toBe(false);
    expect(isEventHandlerPropKey('once')).toBe(false);
    expect(isEventHandlerPropKey('config')).toBe(false);
    expect(isEventHandlerPropKey('js_on_disconnect')).toBe(false);
  });

  it('ONLY resolves action refs on event-handler prop keys', () => {
    const resolveAction = vi.fn(() => () => {});
    const jsPayload = { jsFunction: 'alert(1)', boundArgs: {} };
    const cbPayload = { callbackId: 'cb-1', boundArgs: {} };
    const boundPayload = {
      boundMethod: { targetId: 'el', methodName: 'focus', args: [], kwargs: {} },
    };

    const result = transformProps(
      {
        on_click: cbPayload,
        onValueChange: jsPayload,
        action: boundPayload,
        // Untrusted data props that happen to look like action refs:
        data: jsPayload,
        config: cbPayload,
        online: boundPayload,
        item: { saveProp: 'evil' },
      },
      { resolveAction },
    );

    expect(resolveAction).toHaveBeenCalledTimes(3);
    expect(typeof result.onClick).toBe('function');
    expect(typeof result.onValueChange).toBe('function');
    expect(typeof result.action).toBe('function');

    // Data props remain plain objects and NEVER trigger resolveAction
    expect(result.data).toEqual(jsPayload);
    expect(result.config).toEqual(cbPayload);
    expect(result.online).toEqual(boundPayload);
    expect(result.item).toEqual({ saveProp: 'evil' });
  });
});

// ============================================================================
// 4. Safe bound_method_call Registry (CRIT-06 / contracts.md §5)
// ============================================================================

describe('Safe bound_method_call registry', () => {
  let el: HTMLInputElement;

  beforeEach(() => {
    el = document.createElement('input');
    el.id = 'target-input';
    document.body.appendChild(el);
  });

  afterEach(() => {
    el.remove();
  });

  it('invokes explicitly registered custom methods and supports cleanup', () => {
    const openSpy = vi.fn();
    const unregister = registerBoundMethods(el, { open: openSpy });

    expect(invokeSafeBoundMethod('target-input', 'open', ['arg1'], { force: true })).toBe(true);
    expect(openSpy).toHaveBeenCalledWith('arg1', { force: true });

    unregister();
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    expect(invokeSafeBoundMethod('target-input', 'open')).toBe(false);
    warnSpy.mockRestore();
  });

  it('allows safe native DOM methods in SAFE_NATIVE_DOM_METHODS', () => {
    const focusSpy = vi.spyOn(el, 'focus');
    const selectSpy = vi.spyOn(el, 'select');

    expect(SAFE_NATIVE_DOM_METHODS.has('focus')).toBe(true);
    expect(invokeSafeBoundMethod('target-input', 'focus')).toBe(true);
    expect(focusSpy).toHaveBeenCalledTimes(1);

    expect(invokeSafeBoundMethod('target-input', 'select')).toBe(true);
    expect(selectSpy).toHaveBeenCalledTimes(1);
  });

  it('blocks dangerous DOM gadgets and prototype methods', () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const insertSpy = vi.spyOn(el, 'insertAdjacentHTML');
    const setAttrSpy = vi.spyOn(el, 'setAttribute');
    const removeSpy = vi.spyOn(el, 'remove');

    const forbidden = [
      'insertAdjacentHTML',
      'setAttribute',
      'remove',
      'innerHTML',
      'outerHTML',
      'submit',
      'eval',
      'constructor',
      '__proto__',
      'prototype',
      'appendChild',
    ];

    for (const method of forbidden) {
      expect(invokeSafeBoundMethod('target-input', method, ['beforeend', '<img src=x onerror=alert(1)>'])).toBe(
        false,
      );
    }

    expect(insertSpy).not.toHaveBeenCalled();
    expect(setAttrSpy).not.toHaveBeenCalled();
    expect(removeSpy).not.toHaveBeenCalled();
    expect(document.getElementById('target-input')).toBe(el);

    warnSpy.mockRestore();
  });

  it('actionExecutor BoundMethodCallbackRef uses invokeSafeBoundMethod', async () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const setAttrSpy = vi.spyOn(el, 'setAttribute');
    const focusSpy = vi.spyOn(el, 'focus');

    const blockedExec = createSingleActionExecutor(
      {
        boundMethod: {
          targetId: 'target-input',
          methodName: 'setAttribute',
          args: ['onclick', 'alert(1)'],
          kwargs: {},
        },
      },
      { invokeCallback: vi.fn() },
    );
    await blockedExec({}, []);
    expect(setAttrSpy).not.toHaveBeenCalled();

    const allowedExec = createSingleActionExecutor(
      {
        boundMethod: {
          targetId: 'target-input',
          methodName: 'focus',
          args: [],
          kwargs: {},
        },
      },
      { invokeCallback: vi.fn() },
    );
    await allowedExec({}, []);
    expect(focusSpy).toHaveBeenCalledTimes(1);

    warnSpy.mockRestore();
  });
});

// ============================================================================
// 5. ChainedAction Async / Debounce / Cycle Protection (MED-05)
// ============================================================================

describe('ChainedAction semantics & cycle protection (MED-05)', () => {
  it('awaits debounced steps in serial chains before executing subsequent steps', async () => {
    const order: string[] = [];
    const store = new PropStore();

    const eventManager = {
      invokeCallback: vi.fn(async (id: string) => {
        await new Promise((r) => setTimeout(r, 15));
        order.push(`cb:${id}`);
      }),
    };

    const chain: ChainedActionRef = {
      mode: 'serial',
      chain: [
        { saveProp: 'q', debounce: 40 },
        { callbackId: 'step2', boundArgs: {}, props: ['q'] },
        { callbackId: 'step3', boundArgs: {} },
      ],
    };

    const exec = createChainedActionExecutor(chain, eventManager, store);
    await exec({ value: 'hello' }, []);

    expect(store.get('q')).toBe('hello');
    expect(order).toEqual(['cb:step2', 'cb:step3']);
    expect(eventManager.invokeCallback).toHaveBeenNthCalledWith(
      1,
      'step2',
      { q: 'hello' },
      { value: 'hello' },
    );
  });

  it('cancels superseded debounced serial invocations without firing downstream steps early', async () => {
    const calls: unknown[] = [];
    const store = new PropStore();
    const eventManager = {
      invokeCallback: vi.fn((_id: string, data: Record<string, unknown>) => {
        calls.push(data.q);
      }),
    };

    const chain: ChainedActionRef = {
      mode: 'serial',
      chain: [
        { saveProp: 'q', debounce: 40 },
        { callbackId: 'search', boundArgs: {}, props: ['q'] },
      ],
    };

    const exec = createChainedActionExecutor(chain, eventManager, store);
    const p1 = exec({ value: 'a' }, []);
    await new Promise((r) => setTimeout(r, 10));
    const p2 = exec({ value: 'ab' }, []);

    await Promise.all([p1, p2]);
    expect(calls).toEqual(['ab']);
  });

  it('guards against circular ChainedAction references without stack overflow', async () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const store = new PropStore();
    const circular: ChainedActionRef = {
      mode: 'serial',
      chain: [{ saveProp: 'ok' }],
    };
    circular.chain.push(circular);

    const exec = createChainedActionExecutor(circular, { invokeCallback: vi.fn() }, store);
    await exec({ value: 'safe' }, []);

    expect(store.get('ok')).toBe('safe');
    expect(warnSpy).toHaveBeenCalledWith(
      expect.stringContaining('Circular ChainedAction'),
    );
    warnSpy.mockRestore();
  });

  it('allows reusing the same action object across sibling positions (DAG, not cycle)', async () => {
    const eventManager = { invokeCallback: vi.fn() };
    const shared = { callbackId: 'ping', boundArgs: {} };
    const dag: ChainedActionRef = {
      mode: 'serial',
      chain: [shared, shared],
    };

    const exec = createChainedActionExecutor(dag, eventManager);
    await exec({}, []);
    expect(eventManager.invokeCallback).toHaveBeenCalledTimes(2);
  });
});

// ============================================================================
// 6. sanitizeUrl (contracts.md §6)
// ============================================================================

describe('sanitizeUrl', () => {
  it('allows safe relative, hash, http, https, mailto, and tel URLs', () => {
    expect(sanitizeUrl('/dashboard?tab=1#top')).toBe('/dashboard?tab=1#top');
    expect(sanitizeUrl('./relative/path')).toBe('./relative/path');
    expect(sanitizeUrl('../parent')).toBe('../parent');
    expect(sanitizeUrl('#section-1')).toBe('#section-1');
    expect(sanitizeUrl('https://example.com/docs')).toBe('https://example.com/docs');
    expect(sanitizeUrl('http://example.com')).toBe('http://example.com');
    expect(sanitizeUrl('mailto:hello@example.com')).toBe('mailto:hello@example.com');
    expect(sanitizeUrl('tel:+15551234567')).toBe('tel:+15551234567');
  });

  it('rejects dangerous schemes and control-character obfuscation', () => {
    const dangerous = [
      'javascript:alert(1)',
      'JAVASCRIPT:alert(1)',
      '  java\tscript:alert(1)',
      'java\nscript:alert(1)',
      '\x00javascript:alert(1)',
      '\x01\x02javascript:alert(1)',
      'vbscript:msgbox(1)',
      'data:text/html,<script>alert(1)</script>',
      'data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==',
      'blob:https://example.com/1234-5678',
      'file:///etc/passwd',
    ];

    for (const url of dangerous) {
      expect(sanitizeUrl(url)).toBe('');
      expect(sanitizeUrl(url, { fallback: '#' })).toBe('#');
    }
  });

  it('respects allowExternal, allowProtocolRelative, allowMailto, allowTel, allowHash, and allowBlob options', () => {
    expect(sanitizeUrl('https://evil.example/phish', { allowExternal: false })).toBe('');
    expect(sanitizeUrl('//evil.example/phish', { allowExternal: false })).toBe('');
    expect(sanitizeUrl('//evil.example/phish', { allowExternal: true })).toBe('');
    expect(sanitizeUrl('/\\evil.example/phish', { allowExternal: false })).toBe('');
    expect(sanitizeUrl('/\\evil.example/phish', { allowExternal: true, allowProtocolRelative: true })).toBe('');
    expect(sanitizeUrl('/local/route', { allowExternal: false })).toBe('/local/route');

    expect(
      sanitizeUrl('//cdn.example.com/app', { allowExternal: true, allowProtocolRelative: true }),
    ).toBe('//cdn.example.com/app');
    expect(
      sanitizeUrl('//cdn.example.com/app', { allowExternal: false, allowProtocolRelative: true }),
    ).toBe('');
    expect(sanitizeUrl('mailto:a@b.com', { allowMailto: false })).toBe('');
    expect(sanitizeUrl('tel:+123', { allowTel: false })).toBe('');
    expect(sanitizeUrl('#top', { allowHash: false })).toBe('');
    expect(
      sanitizeUrl('blob:https://example.com/uuid', { allowBlob: true }),
    ).toBe('blob:https://example.com/uuid');
  });

  it('handles undefined and empty inputs cleanly', () => {
    expect(sanitizeUrl(undefined)).toBe('');
    expect(sanitizeUrl('')).toBe('');
    expect(sanitizeUrl('   \t\r\n  ')).toBe('');
    expect(sanitizeUrl(undefined, { fallback: '/' })).toBe('/');
  });
});

// ============================================================================
// 7. CSP-Aware katex-loader.ts (MED-08)
// ============================================================================

describe('katex-loader CSP nonce & retry handling (MED-08)', () => {
  beforeEach(() => {
    document.getElementById('refast-katex-css')?.remove();
    document.querySelectorAll('meta[name="csp-nonce"]').forEach((m) => m.remove());
    resetKatexLoaderCache();
  });

  afterEach(() => {
    document.getElementById('refast-katex-css')?.remove();
    document.querySelectorAll('meta[name="csp-nonce"]').forEach((m) => m.remove());
    resetKatexLoaderCache();
  });

  it('attaches CSP nonce from <meta name="csp-nonce"> to injected <style id="refast-katex-css">', () => {
    const meta = document.createElement('meta');
    meta.name = 'csp-nonce';
    meta.content = 'nonce-abc-123';
    document.head.appendChild(meta);

    expect(getCspNonce()).toBe('nonce-abc-123');

    const style = injectKatexStyles('.katex { color: inherit; }');
    expect(style).not.toBeNull();
    expect(style?.id).toBe('refast-katex-css');
    expect(style?.getAttribute('nonce')).toBe('nonce-abc-123');
    expect(style?.textContent).toBe('.katex { color: inherit; }');
  });

  it('omits nonce attribute when <meta name="csp-nonce"> is absent', () => {
    expect(getCspNonce()).toBeNull();

    const style = injectKatexStyles('.katex { color: inherit; }');
    expect(style).not.toBeNull();
    expect(style?.hasAttribute('nonce')).toBe(false);
  });

  it('resets cached loading promise on error so transient failures can retry', async () => {
    let attempts = 0;
    const flakyLoader = vi.fn(async () => {
      attempts++;
      if (attempts === 1) {
        throw new Error('Transient network error');
      }
      return {
        remarkMath: (() => {}) as never,
        rehypeKatex: (() => {}) as never,
      };
    });

    await expect(loadKatexPlugins(flakyLoader)).rejects.toThrow('Transient network error');

    // Second call must retry instead of returning the rejected cached promise
    const plugins = await loadKatexPlugins(flakyLoader);
    expect(plugins).toBeDefined();
    expect(flakyLoader).toHaveBeenCalledTimes(2);

    // Subsequent call uses the cached resolved promise
    const cached = await loadKatexPlugins(flakyLoader);
    expect(cached).toBe(plugins);
    expect(flakyLoader).toHaveBeenCalledTimes(2);
  });
});
