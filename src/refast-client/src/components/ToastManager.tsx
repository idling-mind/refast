import React, { useEffect, useState } from 'react';
import { Toaster, toast, type ExternalToast } from 'sonner';
import { AnyActionRef, ComponentTree, ToastActionConfig, UpdateMessage } from '../types';
import { useEventManager } from '../events/EventManager';
import { createSingleActionExecutor } from '../utils/actionExecutor';
import { ComponentRenderer } from './ComponentRenderer';
import {
  applyUpdate,
  applyUpdates,
  buildUpdatePayload,
  PendingUpdate,
} from '../state/StateManager';
import { refastBus } from '../utils/eventBus';

/**
 * Safely resolve a toast action or cancel button handler from either:
 * - `{ label, callback: AnyActionRef }` (new action ref schema)
 * - `{ label, callback_id: string }` (legacy callback_id schema)
 *
 * Never crashes `assertNever` on missing or malformed action payloads.
 */
function createToastActionHandler(
  actionConfig: ToastActionConfig,
  eventManager: ReturnType<typeof useEventManager>
): (() => void) | null {
  if (actionConfig.callback && typeof actionConfig.callback === 'object') {
    try {
      const executor = createSingleActionExecutor(
        actionConfig.callback as AnyActionRef,
        eventManager
      );
      return () => {
        void executor({}, []);
      };
    } catch (error) {
      console.error('[Refast] Invalid toast action callback:', error);
      return null;
    }
  }

  if (typeof actionConfig.callback_id === 'string' && actionConfig.callback_id.length > 0) {
    const callbackId = actionConfig.callback_id;
    return () => {
      eventManager.invokeCallback(callbackId, {}, {});
    };
  }

  return null;
}

function DynamicToastContent({ initialTree }: { initialTree: ComponentTree }) {
  const [tree, setTree] = useState<ComponentTree>(initialTree);
  const eventManager = useEventManager();

  useEffect(() => {
    setTree(initialTree);
  }, [initialTree]);

  useEffect(() => {
    return eventManager.onUpdate((message: UpdateMessage) => {
      if (message.type !== 'update') return;

      if (message.componentUpdates && Array.isArray(message.componentUpdates)) {
        const updatesMap = new Map<string, PendingUpdate[]>();
        for (const update of message.componentUpdates) {
          if (update.targetId && update.operation) {
            const updateObj = buildUpdatePayload(update);
            const item: PendingUpdate = { update: updateObj, operation: update.operation };
            const existing = updatesMap.get(update.targetId);
            if (existing) {
              existing.push(item);
            } else {
              updatesMap.set(update.targetId, [item]);
            }
          }
        }
        if (updatesMap.size > 0) {
          setTree((currentTree) => {
            if (!currentTree) return currentTree;
            return applyUpdates(currentTree, updatesMap);
          });
        }
      } else if (message.targetId && message.operation) {
        const targetId = message.targetId;
        const operation = message.operation;
        const updateObj = buildUpdatePayload({
          operation,
          component: message.component,
          props: message.props,
          children: message.children,
          propName: message.propName,
          value: message.value,
        });

        setTree((currentTree) => {
          if (!currentTree) return currentTree;
          return applyUpdate(currentTree, targetId, updateObj, operation);
        });
      }
    });
  }, [eventManager]);

  return <ComponentRenderer tree={tree} />;
}

interface ToastManagerProps {
  className?: string;
  position?: 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right' | 'top-center' | 'bottom-center';
  richColors?: boolean;
  closeButton?: boolean;
  duration?: number;
  expand?: boolean;
  visibleToasts?: number;
  offset?: string | number;
  gap?: number;
  dir?: 'ltr' | 'rtl' | 'auto';
  hotkey?: string[];
  invert?: boolean;
}

/**
 * ToastManager component - manages and displays toast notifications using Sonner.
 * Listens for 'refast:toast' custom events dispatched by the StateManager.
 *
 * Supports all Sonner toast options:
 * - variant: success, error, warning, info, loading, or default
 * - description: secondary text below the message
 * - duration: time in ms (use Infinity for persistent toasts)
 * - position: override default position
 * - dismissible: whether clicking dismisses the toast
 * - closeButton: show a close button
 * - invert: invert the color scheme
 * - action: primary action button with callback
 * - cancel: secondary cancel button with callback
 * - id: custom ID for updating/dismissing
 */
export function ToastManager({
  className,
  position = 'bottom-right',
  richColors = true,
  closeButton = true,
  duration = 4000,
  expand = false,
  visibleToasts = 3,
  offset,
  gap = 14,
  dir = 'auto',
  hotkey = ['altKey', 'KeyT'],
  invert = false,
}: ToastManagerProps): React.ReactElement<any> {
  const eventManager = useEventManager();

  // Detect current theme from document element
  // Detect current theme from document element
  // This syncs with ThemeSwitcher which adds 'dark' or 'light' class to <html>
  const [currentTheme, setCurrentTheme] = useState<'light' | 'dark'>(() => {
    if (typeof document !== 'undefined') {
      return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
    }
    return 'light';
  });

  // Listen for theme changes via MutationObserver on document.documentElement
  useEffect(() => {
    if (typeof document === 'undefined') return;

    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        if (mutation.type === 'attributes' && mutation.attributeName === 'class') {
          const isDark = document.documentElement.classList.contains('dark');
          setCurrentTheme(isDark ? 'dark' : 'light');
        }
      }
    });

    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['class'],
    });

    return () => observer.disconnect();
  }, []);

  // Listen for refast:toast events
  useEffect(() => {
    return refastBus.on('refast:toast', (detail) => {
      const {
        message,
        component,
        variant = 'default',
        description,
        duration: customDuration,
        position: customPosition,
        dismissible = true,
        close_button,
        invert: customInvert,
        action,
        cancel,
        id,
      } = detail;

      // Build toast options
      const options: ExternalToast = {
        description,
        duration: customDuration,
        position: customPosition,
        dismissible,
        closeButton: close_button,
        invert: customInvert,
        id,
      };

      // Add action button if specified (supports both `callback` and legacy `callback_id`)
      if (action) {
        const actionConfig = action as ToastActionConfig;
        const onClick = createToastActionHandler(actionConfig, eventManager);
        options.action = {
          label: actionConfig.label,
          onClick: onClick ?? (() => {}),
        };
      }

      // Add cancel button if specified (supports both `callback` and legacy `callback_id`)
      if (cancel) {
        const cancelConfig = cancel as ToastActionConfig;
        const onClick = createToastActionHandler(cancelConfig, eventManager);
        options.cancel = {
          label: cancelConfig.label,
          onClick: onClick ?? (() => {}),
        };
      }

      // Remove undefined values
      Object.keys(options).forEach((key) => {
        if (options[key as keyof ExternalToast] === undefined) {
          delete options[key as keyof ExternalToast];
        }
      });

      const content = component ? <DynamicToastContent initialTree={component} /> : (message || '');

      // Call the appropriate toast function based on variant
      switch (variant) {
        case 'success':
          toast.success(content, options);
          break;
        case 'destructive':
        case 'error':
          toast.error(content, options);
          break;
        case 'warning':
          toast.warning(content, options);
          break;
        case 'info':
          toast.info(content, options);
          break;
        case 'loading':
          toast.loading(content, options);
          break;
        default:
          toast(content as any, options);
          break;
      }
    });
  }, [eventManager]);

  return (
    <Toaster
      className={className}
      position={position}
      richColors={richColors}
      closeButton={closeButton}
      duration={duration}
      expand={expand}
      visibleToasts={visibleToasts}
      theme={currentTheme}
      offset={offset}
      gap={gap}
      dir={dir}
      hotkey={hotkey}
      invert={invert}
      toastOptions={{
        classNames: {
          toast: 'group',
        }
      }}
      style={{
        fontFamily: 'inherit'
      }}
    />
  );
}

// Export toast function and utilities for programmatic use
export { toast };

/**
 * Dismiss a toast by ID.
 */
export function dismissToast(toastId?: string | number): void {
  toast.dismiss(toastId);
}

/**
 * Show a promise toast that updates based on promise state.
 * Returns the original promise for chaining.
 */
export function promiseToast<T>(
  promise: Promise<T>,
  messages: {
    loading: string;
    success: string | ((data: T) => string);
    error: string | ((error: unknown) => string);
  }
): Promise<T> {
  toast.promise(promise, messages);
  return promise;
}

export default ToastManager;
