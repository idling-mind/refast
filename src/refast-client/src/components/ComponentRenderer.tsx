import React, { useMemo, Suspense, Component, useEffect, useState, useSyncExternalStore } from 'react';
import { ComponentTree, AnyActionRef } from '../types';
import { useEventManager } from '../events/EventManager';
import { componentRegistry } from './registry';
import { EventManagerInterface, createSingleActionExecutor } from '../utils/actionExecutor';
import { transformProps } from '../utils/propTransformer';
import { refastBus } from '../utils/eventBus';

function isDebugEnabled(): boolean {
  return typeof window !== 'undefined' && window.__REFAST_DEBUG__ === true;
}

// ---------------------------------------------------------------------------
// Shared Extension Store (O(1) window listeners instead of O(2N) per component)
// ---------------------------------------------------------------------------

interface ExtensionStoreSnapshot {
  extensionsReady: boolean;
  extensionEpoch: number;
}

const extensionStoreListeners = new Set<() => void>();
let unsubExtensionsReady: (() => void) | null = null;
let unsubExtensionLoaded: (() => void) | null = null;
let extensionSnapshot: ExtensionStoreSnapshot = {
  extensionsReady:
    typeof window !== 'undefined'
      ? ((window as Window & { __REFAST_EXTENSIONS_READY__?: boolean }).__REFAST_EXTENSIONS_READY__ ?? true)
      : true,
  extensionEpoch: 0,
};

function notifyExtensionStore(): void {
  extensionStoreListeners.forEach((listener) => listener());
}

function bumpExtensionEpoch(): void {
  extensionSnapshot = {
    ...extensionSnapshot,
    extensionEpoch: extensionSnapshot.extensionEpoch + 1,
  };
  notifyExtensionStore();
}

function subscribeExtensionStore(listener: () => void): () => void {
  if (extensionStoreListeners.size === 0 && typeof window !== 'undefined') {
    const winReady =
      (window as Window & { __REFAST_EXTENSIONS_READY__?: boolean }).__REFAST_EXTENSIONS_READY__ ?? true;
    if (winReady !== extensionSnapshot.extensionsReady) {
      extensionSnapshot = { ...extensionSnapshot, extensionsReady: winReady };
    }

    unsubExtensionsReady = refastBus.on('refast:extensions-ready', () => {
      if (!extensionSnapshot.extensionsReady) {
        extensionSnapshot = { ...extensionSnapshot, extensionsReady: true };
        notifyExtensionStore();
      }
    });

    unsubExtensionLoaded = refastBus.on('refast:extension-loaded', () => {
      bumpExtensionEpoch();
    });
  }

  extensionStoreListeners.add(listener);

  return () => {
    extensionStoreListeners.delete(listener);
    if (extensionStoreListeners.size === 0) {
      unsubExtensionsReady?.();
      unsubExtensionLoaded?.();
      unsubExtensionsReady = null;
      unsubExtensionLoaded = null;
    }
  };
}

function getExtensionStoreSnapshot(): ExtensionStoreSnapshot {
  if (typeof window !== 'undefined') {
    const winReady = (window as Window & { __REFAST_EXTENSIONS_READY__?: boolean })
      .__REFAST_EXTENSIONS_READY__;
    if (winReady === true && !extensionSnapshot.extensionsReady) {
      extensionSnapshot = { ...extensionSnapshot, extensionsReady: true };
    } else if (winReady === false && extensionSnapshot.extensionsReady) {
      extensionSnapshot = { ...extensionSnapshot, extensionsReady: false };
    }
  }
  return extensionSnapshot;
}

const SERVER_EXTENSION_SNAPSHOT: ExtensionStoreSnapshot = {
  extensionsReady: true,
  extensionEpoch: 0,
};

function useExtensionStore(): ExtensionStoreSnapshot {
  return useSyncExternalStore(
    subscribeExtensionStore,
    getExtensionStoreSnapshot,
    () => SERVER_EXTENSION_SNAPSHOT
  );
}

/**
 * Error boundary that isolates render failures to a single component subtree.
 * Wraps `ComponentObjectRenderer` so failures in `transformProps`,
 * `buildChartElement`, and child component rendering are all caught, and
 * automatically resets when the tree/props update.
 */
interface ErrorBoundaryProps {
  children: React.ReactNode;
  componentType: string;
  resetKey?: unknown;
}
interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

class ComponentErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, errorMessage: error.message };
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps): void {
    if (
      this.state.hasError &&
      (prevProps.resetKey !== this.props.resetKey ||
        prevProps.componentType !== this.props.componentType)
    ) {
      this.setState({ hasError: false, errorMessage: '' });
    }
  }

  componentDidCatch(error: Error): void {
    console.error(`[Refast] Error rendering <${this.props.componentType}>:`, error);
    if (isDebugEnabled()) {
      refastBus.emit('refast:debug-error', {
        type: 'React Render Error',
        message: `Error rendering <${this.props.componentType}>: ${error.message}`,
        timestamp: Date.now(),
        details: { componentType: this.props.componentType, stack: error.stack },
      });
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          data-refast-error={this.props.componentType}
          title={this.state.errorMessage}
          style={{
            display: 'inline-block',
            border: '1px dashed #ef4444',
            borderRadius: 4,
            padding: '2px 6px',
            color: '#ef4444',
            fontSize: 11,
            fontFamily: 'monospace',
          }}
        >
          {`<${this.props.componentType}>`}
        </div>
      );
    }
    return this.props.children;
  }
}

/**
 * Default loading fallback for lazy-loaded components.
 * Shows a subtle shimmer animation that minimises layout shift.
 */
function LazyFallback() {
  return (
    <div
      className="animate-pulse rounded bg-muted/40"
      style={{ minHeight: 24, minWidth: 48 }}
    />
  );
}

/**
 * Merge a rendered component's own props with forwarded parent props
 * (e.g., from Radix `asChild` triggers like Tooltip, Dialog, Popover,
 * DropdownMenu) by composing shared `on*` event handlers, `className`,
 * and `style` while preserving the child's own `id`.
 */
export function mergeComponentProps(
  componentProps: Record<string, unknown>,
  forwardedProps: Record<string, unknown>,
): Record<string, unknown> {
  const merged: Record<string, unknown> = { ...componentProps, ...forwardedProps };

  for (const key of Object.keys(forwardedProps)) {
    const compVal = componentProps[key];
    const forwardedVal = forwardedProps[key];
    if (
      key.length > 2 &&
      key.startsWith('on') &&
      key[2] >= 'A' &&
      key[2] <= 'Z' &&
      typeof compVal === 'function' &&
      typeof forwardedVal === 'function'
    ) {
      merged[key] = (...args: unknown[]) => {
        (compVal as (...a: unknown[]) => unknown)(...args);
        (forwardedVal as (...a: unknown[]) => unknown)(...args);
      };
    }
  }

  if (componentProps.id !== undefined) {
    merged.id = componentProps.id;
  }

  if (
    typeof componentProps.className === 'string' &&
    typeof forwardedProps.className === 'string'
  ) {
    merged.className = `${componentProps.className} ${forwardedProps.className}`;
  }

  if (
    componentProps.style &&
    typeof componentProps.style === 'object' &&
    forwardedProps.style &&
    typeof forwardedProps.style === 'object'
  ) {
    merged.style = {
      ...(componentProps.style as Record<string, unknown>),
      ...(forwardedProps.style as Record<string, unknown>),
    };
  }

  return merged;
}

interface ComponentRendererProps {
  tree: ComponentTree | string;
  onUpdate?: (id: string, component: ComponentTree) => void;
  ref?: React.Ref<HTMLElement>;
  [key: string]: any;
}

/**
 * Renders a component tree from Python backend.
 */
export function ComponentRenderer({ tree, onUpdate, ref, ...rest }: ComponentRendererProps) {
  if (!tree) {
    return null;
  }

  // If it's a valid React element, render it directly
  if (React.isValidElement(tree)) {
    return tree as any;
  }

  // If it's a string, render as text immediately without hitting any object-specific hooks
  if (typeof tree === 'string') {
    return <>{tree}</>;
  }

  // Wrap ComponentObjectRenderer in ComponentErrorBoundary so transformProps,
  // buildChartElement, and child rendering failures are all isolated and recoverable.
  return (
    <ComponentErrorBoundary componentType={tree.type || 'Unknown'} resetKey={tree}>
      <ComponentObjectRenderer tree={tree} onUpdate={onUpdate} ref={ref} {...rest} />
    </ComponentErrorBoundary>
  );
}
ComponentRenderer.displayName = 'ComponentRenderer';

function ComponentObjectRenderer({
  tree,
  onUpdate,
  ref,
  ...rest
}: ComponentRendererProps & { tree: Extract<ComponentTree, object> }) {
  const eventManager = useEventManager();
  const { extensionsReady, extensionEpoch } = useExtensionStore();
  const [extensionPending, setExtensionPending] = useState<boolean>(false);

  if (!tree) {
    return null;
  }

  const { type, id, props, children } = tree;

  const extensionWindow = window as Window & {
    __REFAST_EXTENSION_COMPONENT_MAP__?: Record<string, string>;
    __REFAST_EXTENSION_LOADED__?: Record<string, boolean>;
    __REFAST_LOAD_EXTENSION__?: (name: string) => Promise<void>;
  };
  const mappedExtension = extensionWindow.__REFAST_EXTENSION_COMPONENT_MAP__?.[type];
  const mappedExtensionLoaded = mappedExtension
    ? Boolean(extensionWindow.__REFAST_EXTENSION_LOADED__?.[mappedExtension])
    : false;

  // Re-resolve registry component after extension load events.
  const Component = useMemo(() => componentRegistry.get(type), [type, extensionEpoch]);

  useEffect(() => {
    if (Component) {
      setExtensionPending(false);
      return;
    }

    if (!mappedExtension || mappedExtensionLoaded) {
      return;
    }

    const load = extensionWindow.__REFAST_LOAD_EXTENSION__;
    if (!load) {
      return;
    }

    let cancelled = false;
    setExtensionPending(true);
    load(mappedExtension).finally(() => {
      if (!cancelled) {
        setExtensionPending(false);
        bumpExtensionEpoch();
      }
    });

    return () => {
      cancelled = true;
    };
  }, [Component, mappedExtension, mappedExtensionLoaded, extensionWindow.__REFAST_LOAD_EXTENSION__]);

  // Normalize props: snake_case → camelCase, resolve action refs → handlers,
  // convert formatter strings → functions, strip nulls.
  const processedProps = useMemo(() => {
    return transformProps(props, {
      id,
      resolveAction: (value) => createActionHandler(value, eventManager),
      resolveComponentTree: (value) => (
        <ComponentRenderer tree={value as ComponentTree} onUpdate={onUpdate} />
      ),
    });
  }, [props, id, eventManager, onUpdate]);

  // Render children
  const renderedChildren = useMemo(() => {
    if (!children || children.length === 0) {
      return null;
    }

    const isChartComponent = (compType: string) => componentRegistry.getChunkName(compType) === 'charts';
    const isChartParent = isChartComponent(type);

    // Define a recursive unwrap function for Recharts children (e.g. XAxis, Line, Cell, Label)
    const buildChartElement = (node: any, i: number): React.ReactNode => {
      if (typeof node === 'string') return node;
      const RComp = componentRegistry.get(node.type) as any;
      if (!RComp || !isChartComponent(node.type)) {
        // Fall back to normal renderer if it's NOT a charts component (e.g. Tooltip custom content)
        return <ComponentRenderer key={node.id || i} tree={node} onUpdate={onUpdate} />;
      }

      const nProps: Record<string, unknown> = {
        key: node.id || i,
        ...transformProps(node.props || {}, {
          resolveComponentTree: (value) => (
            <ComponentRenderer tree={value as ComponentTree} onUpdate={onUpdate} />
          ),
        }),
      };

      const nChildren = (node.children || [])
        .filter((c: any) => c != null && c !== 'None')
        .map((c: any, ci: number) => buildChartElement(c, ci));

      return React.createElement(RComp, nProps, nChildren.length > 0 ? nChildren : undefined);
    };

    return children
      .filter((child: any) => child != null && child !== 'None')
      .map((child: any, index: number) => {
        if (React.isValidElement(child)) {
          return child;
        }
        if (typeof child === 'string') return child;

        // Recharts requires direct elements, not wrapped by ComponentRenderer/Suspense
        if (isChartParent && isChartComponent(child.type)) {
          return buildChartElement(child, index);
        }

        return (
          <ComponentRenderer
            key={typeof child === 'string' ? index : child.id || index}
            tree={child}
            onUpdate={onUpdate}
          />
        );
      });
  }, [children, onUpdate, type]);

  if (!Component) {
    // If this type is known to come from an extension, keep waiting until the
    // extension script is confirmed loaded and registration has a chance to apply.
    if (!extensionsReady || extensionPending || Boolean(mappedExtension && !mappedExtensionLoaded)) {
      return <LazyFallback />;
    }
    console.warn(`Unknown component type: ${type}`);
    const debugMode = isDebugEnabled();
    if (debugMode) {
      refastBus.emit('refast:debug-error', {
        type: 'Missing Component Definition',
        message: `Component type '${type}' is not registered in the client.`,
        timestamp: Date.now(),
        details: { componentType: type, componentId: id, tree },
      });
    }
    if (!debugMode) {
      return null;
    }
    return (
      <span
        className="relative group inline-flex items-center gap-1.5 px-2 py-1 rounded border border-destructive/30 bg-destructive/5 text-destructive text-xs font-mono cursor-pointer hover:bg-destructive/10 transition-colors"
        data-unknown-type={type}
      >
        <span className="w-1.5 h-1.5 rounded-full bg-destructive animate-pulse" />
        Unknown: {type}

        {/* Simple hover popup tooltip */}
        <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 w-96 p-4 rounded-lg border border-border bg-popover text-popover-foreground shadow-md invisible opacity-0 group-hover:visible group-hover:opacity-100 transition-opacity duration-150 z-50 pointer-events-auto text-left">
          <span className="block space-y-2">
            <span className="block font-semibold text-sm text-foreground">Missing Component Definition</span>
            <span className="block text-xs text-muted-foreground">
              Component <code className="px-1 py-0.5 rounded bg-muted font-mono">{type}</code> is not registered on the client.
            </span>
            <span className="block rounded bg-muted p-2 max-h-60 overflow-auto">
              <pre className="text-[10px] font-mono whitespace-pre-wrap break-all">
                {JSON.stringify(tree, null, 2)}
              </pre>
            </span>
          </span>
        </span>
      </span>
    );
  }

  // Handle parentStyle for wrapper div
  const { parentStyle, ...componentProps } = processedProps;

  // Merge componentProps with forwarded `rest` props (e.g., from Radix `asChild`
  // triggers like Tooltip, Dialog, Popover, DropdownMenu) by composing shared
  // event handlers, className, and style instead of letting `rest` clobber them.
  const mergedProps = mergeComponentProps(componentProps, rest);

  // Determine if the component is lazy (needs Suspense boundary)
  const needsSuspense = componentRegistry.isLazy(type);

  // Only pass ref forward if this is actually a forwardRef capable component.
  const isChart = componentRegistry.getChunkName(type) === 'charts';
  const shouldPassRef = !isChart;

  const componentElement = shouldPassRef ? (
    <Component {...mergedProps} data-refast-id={id} ref={ref}>
      {renderedChildren}
    </Component>
  ) : (
    <Component {...mergedProps} data-refast-id={id}>
      {renderedChildren}
    </Component>
  );

  // Wrap in Suspense if this component was lazily resolved
  const wrappedElement = needsSuspense ? (
    <Suspense fallback={<LazyFallback />}>
      {componentElement}
    </Suspense>
  ) : (
    componentElement
  );

  if (parentStyle) {
    return (
      <div
        style={parentStyle as React.CSSProperties}
        className="refast-component-wrapper"
        data-wrapper-for={id}
      >
        {wrappedElement}
      </div>
    );
  }

  return wrappedElement;
}
ComponentObjectRenderer.displayName = 'ComponentObjectRenderer';

/**
 * Helper to recursively check if stopPropagation is enabled on any action in the hierarchy.
 */
function shouldStopPropagation(ref: AnyActionRef): boolean {
  if (!ref) return false;
  if ('stopPropagation' in ref && ref.stopPropagation) return true;
  if ('chain' in ref && Array.isArray(ref.chain)) {
    return ref.chain.some(shouldStopPropagation);
  }
  return false;
}

/**
 * Helper to recursively check if preventDefault is enabled on any action in the hierarchy.
 */
function shouldPreventDefault(ref: AnyActionRef): boolean {
  if (!ref) return false;
  if ('preventDefault' in ref && ref.preventDefault) return true;
  if ('chain' in ref && Array.isArray(ref.chain)) {
    return ref.chain.some(shouldPreventDefault);
  }
  return false;
}

/**
 * Create the top-level React event handler for any action ref.
 * Called via `resolveAction` in transformProps for every action ref value.
 */
function createActionHandler(
  ref: AnyActionRef,
  eventManager: EventManagerInterface,
): (...args: unknown[]) => void {
  const executor = createSingleActionExecutor(ref, eventManager);

  return (...args: unknown[]) => {
    const event = args[0];
    if (event && typeof event === 'object') {
      if (shouldStopPropagation(ref)) {
        if ('stopPropagation' in event && typeof (event as any).stopPropagation === 'function') {
          (event as any).stopPropagation();
        }
      }
      if (shouldPreventDefault(ref)) {
        if ('preventDefault' in event && typeof (event as any).preventDefault === 'function') {
          (event as any).preventDefault();
        }
      }
    }

    const eventData = extractEventData(args);
    // Fire-and-forget — React event handlers are synchronous
    executor(eventData, args);
  };
}

/**
 * Extract relevant data from event arguments.
 */
function extractEventData(args: unknown[]): Record<string, unknown> {
  if (args.length === 0) return {};

  const first = args[0];

  // Date object (e.g., Calendar onSelect in single mode)
  if (first instanceof Date) {
    const offset = first.getTimezoneOffset();
    const adjusted = new Date(first.getTime() - offset * 60 * 1000);
    const iso = adjusted.toISOString();
    return {
      value: iso,
      date: iso,
    };
  }

  // Array payloads (e.g., Slider onValueChange) should be available as
  // event.value for save_prop("key"), while keeping index access ("0", "1").
  if (Array.isArray(first)) {
    const cleanArray = first.map((item) => {
      if (item instanceof Date) {
        const offset = item.getTimezoneOffset();
        return new Date(item.getTime() - offset * 60 * 1000).toISOString();
      }
      return item;
    });
    return {
      ...cleanArray,
      value: cleanArray,
    };
  }

  // React event
  if (first && typeof first === 'object' && 'target' in first) {
    const event = first as React.SyntheticEvent<HTMLInputElement>;
    const target = event.target as HTMLInputElement;
    const data: Record<string, unknown> = {};

    data.defaultPrevented = event.defaultPrevented;
    data.default_prevented = event.defaultPrevented;
    if (typeof (event as any).isPropagationStopped === 'function') {
      data.propagationStopped = (event as any).isPropagationStopped();
      data.propagation_stopped = (event as any).isPropagationStopped();
    }

    // Only extract form-field properties from actual form elements.
    // Buttons and their children have empty/undefined value/name which
    // would pollute callback kwargs inconsistently.
    const tag = target.tagName?.toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea') {
      data.value = target.value;
      data.name = target.name;
      if (target.type === 'checkbox' || target.type === 'radio') {
        data.checked = target.checked;
      }
    }

    // Extract keyboard event properties (onKeyDown, onKeyUp, onKeyPress)
    if ('key' in event) {
      const ke = event as unknown as React.KeyboardEvent;
      data.key = ke.key;
      data.code = ke.code;
      if (ke.altKey) data.altKey = true;
      if (ke.ctrlKey) data.ctrlKey = true;
      if (ke.metaKey) data.metaKey = true;
      if (ke.shiftKey) data.shiftKey = true;
      if (ke.repeat) data.repeat = true;
    }

    return data;
  }

  // Plain value
  if (typeof first === 'string' || typeof first === 'number' || typeof first === 'boolean') {
    return { value: first };
  }

  // Object
  if (typeof first === 'object' && first !== null) {
    const cleanObj: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(first)) {
      if (v instanceof Date) {
        const offset = v.getTimezoneOffset();
        cleanObj[k] = new Date(v.getTime() - offset * 60 * 1000).toISOString();
      } else {
        cleanObj[k] = v;
      }
    }
    return cleanObj;
  }

  return {};
}
