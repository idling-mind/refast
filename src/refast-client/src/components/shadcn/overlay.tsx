/**
 * Overlay Components using Radix UI primitives
 * Dialog, Sheet, Drawer, HoverCard, Popover
 */

import * as React from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import * as PopoverPrimitive from '@radix-ui/react-popover';
import * as HoverCardPrimitive from '@radix-ui/react-hover-card';
import { cn } from '../../utils';
import { registerBoundMethods } from '../../utils/actionExecutor';
import type { BaseProps, ChildrenProp } from './types';
import { Icon } from './icon';

// ============================================================================
// Overlay Context & Helpers
// ============================================================================

interface OverlayContextType {
  backdrop?: boolean;
  isModal?: boolean;
  width?: string;
  height?: string;
  maxWidth?: string;
  maxHeight?: string;
  side?: 'top' | 'right' | 'bottom' | 'left';
  align?: 'start' | 'center' | 'end';
  sideOffset?: number;
  contentClassName?: string;
  contentStyle?: React.CSSProperties;
}

const OverlayContext = React.createContext<OverlayContextType>({ backdrop: true, isModal: true });

function getSingleValidElement(node: React.ReactNode): React.ReactElement | null {
  if (React.Children.count(node) !== 1) return null;
  const first = React.Children.toArray(node)[0];
  return React.isValidElement(first) ? first : null;
}

function hasCompositionalChildren(
  children: React.ReactNode,
  componentTypes: ReadonlySet<React.ComponentType<any>>,
  componentNames: ReadonlySet<string>
): boolean {
  let found = false;
  React.Children.forEach(children, (child) => {
    if (found || !React.isValidElement(child)) return;
    const props = child.props as Record<string, unknown> | undefined;
    if (props && props['data-refast-compositional']) {
      found = true;
      return;
    }
    if (typeof child.type === 'function' && componentTypes.has(child.type as React.ComponentType<any>)) {
      found = true;
      return;
    }
    if (props && 'tree' in props && typeof props.tree === 'object' && props.tree !== null) {
      const tree = props.tree as { type?: string; props?: Record<string, unknown> };
      if ((tree.type && componentNames.has(tree.type)) || tree.props?.['data-refast-compositional']) {
        found = true;
        return;
      }
    }
    if (child.type === React.Fragment && props?.children) {
      if (hasCompositionalChildren(props.children as React.ReactNode, componentTypes, componentNames)) {
        found = true;
      }
    }
  });
  return found;
}


// ============================================================================
// Hook for Overlay State & Dynamic Binding
// ============================================================================

export interface UseBoundOverlayProps {
  id?: string;
  openProp?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
}

export function useBoundOverlay({
  id,
  openProp,
  defaultOpen = false,
  onOpenChange,
}: UseBoundOverlayProps) {
  const isControlled = openProp !== undefined;
  const [localOpen, setLocalOpen] = React.useState(defaultOpen);
  const open = isControlled ? openProp : localOpen;

  const openRef = React.useRef(open);
  openRef.current = open;

  const handleOpenChange = React.useCallback(
    (nextOpen: boolean) => {
      if (!isControlled) {
        setLocalOpen(nextOpen);
      }
      onOpenChange?.(nextOpen);
    },
    [isControlled, onOpenChange]
  );

  const wrapperRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!id) return;
    const el = document.getElementById(id) || wrapperRef.current;
    if (!el) return;

    if (el.id !== id) {
      el.id = id;
    }

    const openFn = () => handleOpenChange(true);
    const closeFn = () => handleOpenChange(false);
    const toggleFn = () => handleOpenChange(!openRef.current);

    const unregister = registerBoundMethods(el, {
      open: openFn,
      show: openFn,
      expand: openFn,
      close: closeFn,
      hide: closeFn,
      collapse: closeFn,
      toggle: toggleFn,
    });

    // Keep element properties for direct imperative access and existing unit tests
    (el as any).open = openFn;
    (el as any).show = openFn;
    (el as any).expand = openFn;
    (el as any).close = closeFn;
    (el as any).hide = closeFn;
    (el as any).collapse = closeFn;
    (el as any).toggle = toggleFn;

    return () => {
      unregister();
      delete (el as any).open;
      delete (el as any).show;
      delete (el as any).expand;
      delete (el as any).close;
      delete (el as any).hide;
      delete (el as any).collapse;
      delete (el as any).toggle;
    };
  }, [id, handleOpenChange]);

  return {
    open,
    handleOpenChange,
    wrapperRef,
  };
}


// ============================================================================
// Dialog
// ============================================================================

export interface DialogProps extends BaseProps, ChildrenProp {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  title?: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm?: () => void;
  onCancel?: () => void;
  trigger?: React.ReactNode;
  variant?: 'default' | 'destructive';
  backdrop?: boolean;
  modal?: boolean;
  width?: string;
  height?: string;
  maxWidth?: string;
  maxHeight?: string;
}

export function Dialog({
  id,
  open: openProp,
  defaultOpen = false,
  onOpenChange,
  title,
  description,
  confirmLabel = 'Continue',
  cancelLabel = 'Cancel',
  onConfirm,
  onCancel,
  trigger,
  variant = 'default',
  className,
  style,
  children,
  backdrop = true,
  modal,
  width,
  height,
  maxWidth,
  maxHeight,
  'data-refast-id': dataRefastId,
  ...props
}: DialogProps & { 'data-refast-id'?: string }) {
  const { open, handleOpenChange, wrapperRef } = useBoundOverlay({
    id,
    openProp,
    defaultOpen,
    onOpenChange,
  });

  const handleConfirm = () => {
    onConfirm?.();
    handleOpenChange(false);
  };

  const handleCancel = () => {
    onCancel?.();
    handleOpenChange(false);
  };

  const isModal = modal ?? backdrop;

  const contentStyle = {
    ...style,
    ...(width !== undefined && { width }),
    ...(height !== undefined && { height }),
    ...(maxWidth !== undefined ? { maxWidth } : (width !== undefined && { maxWidth: 'none' })),
    ...(maxHeight !== undefined ? { maxHeight } : (height !== undefined && { maxHeight: 'none' })),
  };

  const isCompositional = !trigger && hasCompositionalChildren(
    children,
    new Set([DialogContent, DialogTrigger]),
    new Set(['DialogContent', 'DialogTrigger'])
  );

  const rootOpenProps = openProp === undefined ? { defaultOpen } : {};
  const triggerElement = getSingleValidElement(trigger);

  const renderContent = () => {
    if (isCompositional) {
      return (
        <DialogPrimitive.Root open={open} {...rootOpenProps} onOpenChange={handleOpenChange} modal={isModal}>
          {children}
        </DialogPrimitive.Root>
      );
    }

    return (
      <DialogPrimitive.Root open={open} {...rootOpenProps} onOpenChange={handleOpenChange} modal={isModal}>
        {trigger && (
          <DialogPrimitive.Trigger asChild={!!triggerElement}>
            {triggerElement ?? trigger}
          </DialogPrimitive.Trigger>
        )}
        <DialogPrimitive.Portal>
          {backdrop && (
            <DialogPrimitive.Overlay
              className={cn(
                'fixed inset-0 z-50 bg-black/80',
                'data-[state=open]:animate-in data-[state=closed]:animate-out',
                'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0'
              )}
            />
          )}
          <DialogPrimitive.Content
            className={cn(
              'fixed left-[50%] top-[50%] z-50 w-full max-w-lg translate-x-[-50%] translate-y-[-50%] gap-4',
              (className?.includes('flex') || height !== undefined) ? 'flex flex-col' : 'grid',
              'border bg-background p-6 shadow-lg duration-200',
              'data-[state=open]:animate-in data-[state=closed]:animate-out',
              'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
              'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
              'data-[state=closed]:slide-out-to-left-1/2 data-[state=closed]:slide-out-to-top-[48%]',
              'data-[state=open]:slide-in-from-left-1/2 data-[state=open]:slide-in-from-top-[48%]',
              'sm:rounded-lg',
              !backdrop && 'shadow-2xl border-2',
              className
            )}
            style={contentStyle}
            onPointerDownOutside={(e) => {
              if (!isModal) {
                e.preventDefault();
              }
            }}
            onInteractOutside={(e) => {
              if (!isModal) {
                e.preventDefault();
              }
            }}
            {...props}
          >
            <div className="flex flex-col space-y-2 text-center sm:text-left">
              {title && (
                <DialogPrimitive.Title className="text-lg font-semibold">
                  {title}
                </DialogPrimitive.Title>
              )}
              {description && (
                <DialogPrimitive.Description className="text-sm text-muted-foreground">
                  {description}
                </DialogPrimitive.Description>
              )}
            </div>
            {children}
            <div className="flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2">
              <button
                type="button"
                onClick={handleCancel}
                className={cn(
                  'inline-flex h-10 items-center justify-center rounded-md px-4 py-2',
                  'border border-input bg-background hover:bg-accent hover:text-accent-foreground',
                  'text-sm font-medium ring-offset-background transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                  'disabled:pointer-events-none disabled:opacity-50',
                  'mt-2 sm:mt-0'
                )}
              >
                {cancelLabel}
              </button>
              <button
                type="button"
                onClick={handleConfirm}
                className={cn(
                  'inline-flex h-10 items-center justify-center rounded-md px-4 py-2',
                  'text-sm font-medium ring-offset-background transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                  'disabled:pointer-events-none disabled:opacity-50',
                  variant === 'destructive'
                    ? 'bg-destructive text-destructive-foreground hover:bg-destructive/90'
                    : 'bg-primary text-primary-foreground hover:bg-primary/90'
                )}
              >
                {confirmLabel}
              </button>
            </div>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    );
  };

  return (
    <div id={id} ref={wrapperRef} style={{ display: 'contents' }} data-refast-id={dataRefastId}>
      <OverlayContext.Provider
        value={{
          backdrop,
          isModal,
          width,
          height,
          maxWidth,
          maxHeight,
          contentClassName: isCompositional ? className : undefined,
          contentStyle: isCompositional ? style : undefined,
        }}
      >
        {renderContent()}
      </OverlayContext.Provider>
    </div>
  );
}

// ============================================================================
// Dialog (Compositional API)
// ============================================================================

export interface DialogTriggerProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function DialogTrigger({
  id,
  asChild = true,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogTriggerProps) {
  const singleChild = getSingleValidElement(children);
  const shouldUseAsChild = asChild && !!singleChild;

  return (
    <DialogPrimitive.Trigger
      asChild={shouldUseAsChild}
      className={className}
      {...(id !== undefined ? { id } : {})}
      {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
      {...props}
    >
      {shouldUseAsChild ? singleChild : children}
    </DialogPrimitive.Trigger>
  );
}

export interface DialogContentProps extends BaseProps, ChildrenProp {
  style?: React.CSSProperties;
  width?: string;
  height?: string;
  maxWidth?: string;
  maxHeight?: string;
  'data-refast-id'?: string;
}

export function DialogContent({
  id,
  className,
  style,
  width: contentWidth,
  height: contentHeight,
  maxWidth: contentMaxWidth,
  maxHeight: contentMaxHeight,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogContentProps) {
  const {
    backdrop,
    isModal,
    width: contextWidth,
    height: contextHeight,
    maxWidth: contextMaxWidth,
    maxHeight: contextMaxHeight,
    contentClassName,
    contentStyle: contextStyle,
  } = React.useContext(OverlayContext);
  const width = contentWidth ?? contextWidth;
  const height = contentHeight ?? contextHeight;
  const maxWidth = contentMaxWidth ?? contextMaxWidth;
  const maxHeight = contentMaxHeight ?? contextMaxHeight;
  const mergedClassName = cn(contentClassName, className);

  const contentStyle = {
    ...contextStyle,
    ...style,
    ...(width !== undefined && { width }),
    ...(height !== undefined && { height }),
    ...(maxWidth !== undefined ? { maxWidth } : (width !== undefined && { maxWidth: 'none' })),
    ...(maxHeight !== undefined ? { maxHeight } : (height !== undefined && { maxHeight: 'none' })),
  };

  return (
    <DialogPrimitive.Portal>
      {backdrop && (
        <DialogPrimitive.Overlay
          className={cn(
            'fixed inset-0 z-50 bg-black/80',
            'data-[state=open]:animate-in data-[state=closed]:animate-out',
            'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0'
          )}
        />
      )}
      <DialogPrimitive.Content
        id={id}
        data-refast-id={dataRefastId}
        className={cn(
          'fixed left-[50%] top-[50%] z-50 w-full max-w-lg translate-x-[-50%] translate-y-[-50%] gap-4',
          (mergedClassName?.includes('flex') || height !== undefined) ? 'flex flex-col' : 'grid',
          'border bg-background p-6 shadow-lg duration-200',
          'data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
          'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
          'data-[state=closed]:slide-out-to-left-1/2 data-[state=closed]:slide-out-to-top-[48%]',
          'data-[state=open]:slide-in-from-left-1/2 data-[state=open]:slide-in-from-top-[48%]',
          'sm:rounded-lg',
          !backdrop && 'shadow-2xl border-2',
          mergedClassName
        )}
        style={contentStyle}
        onPointerDownOutside={(e) => {
          if (!isModal) {
            e.preventDefault();
          }
        }}
        onInteractOutside={(e) => {
          if (!isModal) {
            e.preventDefault();
          }
        }}
        {...props}
      >
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}

export interface DialogHeaderProps extends BaseProps, ChildrenProp {
  'data-refast-id'?: string;
}

export function DialogHeader({
  id,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogHeaderProps) {
  return (
    <div id={id} data-refast-id={dataRefastId} className={cn('flex flex-col space-y-2 text-center sm:text-left', className)} {...props}>
      {children}
    </div>
  );
}

export interface DialogFooterProps extends BaseProps, ChildrenProp {
  'data-refast-id'?: string;
}

export function DialogFooter({
  id,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogFooterProps) {
  return (
    <div id={id} data-refast-id={dataRefastId} className={cn('flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2', className)} {...props}>
      {children}
    </div>
  );
}

export interface DialogTitleProps extends BaseProps, ChildrenProp {
  title?: string;
  'data-refast-id'?: string;
}

export function DialogTitle({
  id,
  title,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogTitleProps) {
  return (
    <DialogPrimitive.Title id={id} data-refast-id={dataRefastId} className={cn('text-lg font-semibold', className)} {...props}>
      {title || children}
    </DialogPrimitive.Title>
  );
}

export interface DialogDescriptionProps extends BaseProps, ChildrenProp {
  description?: string;
  'data-refast-id'?: string;
}

export function DialogDescription({
  id,
  description,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogDescriptionProps) {
  return (
    <DialogPrimitive.Description id={id} data-refast-id={dataRefastId} className={cn('text-sm text-muted-foreground', className)} {...props}>
      {description || children}
    </DialogPrimitive.Description>
  );
}

export interface DialogActionProps extends BaseProps, ChildrenProp {
  label?: string;
  onClick?: () => void;
  'data-refast-id'?: string;
}

export function DialogAction({
  id,
  label,
  onClick,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogActionProps) {
  return (
    <DialogPrimitive.Close
      id={id}
      data-refast-id={dataRefastId}
      onClick={onClick}
      className={cn(
        'inline-flex h-10 items-center justify-center rounded-md px-4 py-2',
        'bg-primary text-primary-foreground hover:bg-primary/90',
        'text-sm font-medium ring-offset-background transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
        'disabled:pointer-events-none disabled:opacity-50',
        className
      )}
      {...props}
    >
      {label || children}
    </DialogPrimitive.Close>
  );
}

export interface DialogCancelProps extends BaseProps, ChildrenProp {
  label?: string;
  onClick?: () => void;
  'data-refast-id'?: string;
}

export function DialogCancel({
  id,
  label,
  onClick,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DialogCancelProps) {
  return (
    <DialogPrimitive.Close
      id={id}
      data-refast-id={dataRefastId}
      onClick={onClick}
      className={cn(
        'inline-flex h-10 items-center justify-center rounded-md px-4 py-2',
        'border border-input bg-background hover:bg-accent hover:text-accent-foreground',
        'text-sm font-medium ring-offset-background transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
        'disabled:pointer-events-none disabled:opacity-50',
        'mt-2 sm:mt-0',
        className
      )}
      {...props}
    >
      {label || children}
    </DialogPrimitive.Close>
  );
}

// ============================================================================
// Sheet (Compositional API)
// ============================================================================

import * as SheetPrimitive from '@radix-ui/react-dialog';

export interface SheetProps extends BaseProps, ChildrenProp {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  backdrop?: boolean;
  modal?: boolean;
  width?: string;
  height?: string;
  maxWidth?: string;
  maxHeight?: string;
}

export function Sheet({
  id,
  open: openProp,
  defaultOpen = false,
  onOpenChange,
  className,
  style,
  children,
  backdrop = true,
  modal,
  width,
  height,
  maxWidth,
  maxHeight,
  'data-refast-id': dataRefastId,
  ...props
}: SheetProps & { 'data-refast-id'?: string }) {
  const { open, handleOpenChange, wrapperRef } = useBoundOverlay({
    id,
    openProp,
    defaultOpen,
    onOpenChange,
  });

  const isModal = modal ?? backdrop;
  const rootOpenProps = openProp === undefined ? { defaultOpen } : {};

  return (
    <div id={id} ref={wrapperRef} style={{ display: 'contents' }} data-refast-id={dataRefastId} {...props}>
      <OverlayContext.Provider
        value={{
          backdrop,
          isModal,
          width,
          height,
          maxWidth,
          maxHeight,
          contentClassName: className,
          contentStyle: style,
        }}
      >
        <SheetPrimitive.Root
          open={open}
          {...rootOpenProps}
          onOpenChange={handleOpenChange}
          modal={isModal}
        >
          {children}
        </SheetPrimitive.Root>
      </OverlayContext.Provider>
    </div>
  );
}

export interface SheetTriggerProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function SheetTrigger({
  id,
  asChild = false,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: SheetTriggerProps) {
  const singleChild = getSingleValidElement(children);

  // When asChild is false, Radix renders its own button element
  // When asChild is true, we need to ensure we have a proper element to clone into
  if (asChild && singleChild) {
    return (
      <SheetPrimitive.Trigger
        asChild
        className={className}
        {...(id !== undefined ? { id } : {})}
        {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
        {...props}
      >
        {singleChild}
      </SheetPrimitive.Trigger>
    );
  }

  // Render as a native button that contains the children
  return (
    <SheetPrimitive.Trigger
      id={id}
      data-refast-id={dataRefastId}
      className={cn('inline-flex', className)}
      {...props}
    >
      {children}
    </SheetPrimitive.Trigger>
  );
}

export interface SheetCloseProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function SheetClose({
  id,
  asChild = true,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: SheetCloseProps) {
  const singleChild = getSingleValidElement(children);
  const shouldUseAsChild = asChild && !!singleChild;

  return (
    <SheetPrimitive.Close
      asChild={shouldUseAsChild}
      className={className}
      {...(id !== undefined ? { id } : {})}
      {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
      {...props}
    >
      {shouldUseAsChild ? singleChild : children}
    </SheetPrimitive.Close>
  );
}

export interface SheetContentProps extends BaseProps, ChildrenProp {
  side?: 'top' | 'right' | 'bottom' | 'left';
  style?: React.CSSProperties;
  width?: string;
  height?: string;
  maxWidth?: string;
  maxHeight?: string;
  'data-refast-id'?: string;
}

export function SheetContent({
  id,
  side = 'right',
  className,
  style,
  width: contentWidth,
  height: contentHeight,
  maxWidth: contentMaxWidth,
  maxHeight: contentMaxHeight,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: SheetContentProps) {
  const {
    backdrop,
    isModal,
    width: contextWidth,
    height: contextHeight,
    maxWidth: contextMaxWidth,
    maxHeight: contextMaxHeight,
    contentClassName,
    contentStyle: contextStyle,
  } = React.useContext(OverlayContext);
  const width = contentWidth ?? contextWidth;
  const height = contentHeight ?? contextHeight;
  const maxWidth = contentMaxWidth ?? contextMaxWidth;
  const maxHeight = contentMaxHeight ?? contextMaxHeight;
  const mergedClassName = cn(contentClassName, className);

  const contentStyle = {
    ...contextStyle,
    ...style,
    ...(width !== undefined && { width }),
    ...(height !== undefined && { height }),
    ...(maxWidth !== undefined ? { maxWidth } : (width !== undefined && { maxWidth: 'none' })),
    ...(maxHeight !== undefined ? { maxHeight } : (height !== undefined && { maxHeight: 'none' })),
  };

  const sideClasses = {
    top: 'inset-x-0 top-0 border-b data-[state=closed]:slide-out-to-top data-[state=open]:slide-in-from-top',
    bottom: 'inset-x-0 bottom-0 border-t data-[state=closed]:slide-out-to-bottom data-[state=open]:slide-in-from-bottom',
    left: 'inset-y-0 left-0 h-full w-3/4 border-r data-[state=closed]:slide-out-to-left data-[state=open]:slide-in-from-left sm:max-w-sm',
    right: 'inset-y-0 right-0 h-full w-3/4 border-l data-[state=closed]:slide-out-to-right data-[state=open]:slide-in-from-right sm:max-w-sm',
  };

  return (
    <SheetPrimitive.Portal>
      {backdrop && (
        <SheetPrimitive.Overlay
          className={cn(
            'fixed inset-0 z-50 bg-black/80',
            'data-[state=open]:animate-in data-[state=closed]:animate-out',
            'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0'
          )}
        />
      )}
      <SheetPrimitive.Content
        id={id}
        data-refast-id={dataRefastId}
        className={cn(
          'fixed z-50 gap-4 bg-background p-6 shadow-lg transition ease-in-out',
          'data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:duration-300 data-[state=open]:duration-500',
          mergedClassName?.includes('grid') ? 'grid' : 'flex flex-col',
          sideClasses[side],
          !backdrop && 'shadow-2xl border-2',
          mergedClassName
        )}
        style={contentStyle}
        onPointerDownOutside={(e) => {
          if (!isModal) {
            e.preventDefault();
          }
        }}
        onInteractOutside={(e) => {
          if (!isModal) {
            e.preventDefault();
          }
        }}
        {...props}
      >
        {children}
        <SheetPrimitive.Close
          className={cn(
            'absolute right-4 top-4 rounded-sm opacity-70 ring-offset-background transition-opacity',
            'hover:opacity-100 focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2',
            'disabled:pointer-events-none data-[state=open]:bg-secondary'
          )}
        >
          <svg
            xmlns="http://www.w3.org/2000/svg"
            width="24"
            height="24"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="h-4 w-4"
          >
            <line x1="18" y1="6" x2="6" y2="18" />
            <line x1="6" y1="6" x2="18" y2="18" />
          </svg>
          <span className="sr-only">Close</span>
        </SheetPrimitive.Close>
      </SheetPrimitive.Content>
    </SheetPrimitive.Portal>
  );
}

export interface SheetHeaderProps extends BaseProps, ChildrenProp {
  'data-refast-id'?: string;
}

export function SheetHeader({
  id,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: SheetHeaderProps) {
  return (
    <div id={id} data-refast-id={dataRefastId} className={cn('flex flex-col space-y-2 text-center sm:text-left', className)} {...props}>
      {children}
    </div>
  );
}

export interface SheetFooterProps extends BaseProps, ChildrenProp {
  'data-refast-id'?: string;
}

export function SheetFooter({
  id,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: SheetFooterProps) {
  return (
    <div id={id} data-refast-id={dataRefastId} className={cn('flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2', className)} {...props}>
      {children}
    </div>
  );
}

export interface SheetTitleProps extends BaseProps, ChildrenProp {
  title?: string;
  'data-refast-id'?: string;
}

export function SheetTitle({
  id,
  title,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: SheetTitleProps) {
  return (
    <SheetPrimitive.Title id={id} data-refast-id={dataRefastId} className={cn('text-lg font-semibold text-foreground', className)} {...props}>
      {title || children}
    </SheetPrimitive.Title>
  );
}

export interface SheetDescriptionProps extends BaseProps, ChildrenProp {
  description?: string;
  'data-refast-id'?: string;
}

export function SheetDescription({
  id,
  description,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: SheetDescriptionProps) {
  return (
    <SheetPrimitive.Description id={id} data-refast-id={dataRefastId} className={cn('text-sm text-muted-foreground', className)} {...props}>
      {description || children}
    </SheetPrimitive.Description>
  );
}

// ============================================================================
// Drawer
// ============================================================================

export interface DrawerProps extends BaseProps, ChildrenProp {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  title?: string;
  description?: string;
  shouldScaleBackground?: boolean;
  backdrop?: boolean;
  modal?: boolean;
  width?: string;
  height?: string;
  maxWidth?: string;
  maxHeight?: string;
}

export function Drawer({
  id,
  open: openProp,
  defaultOpen = false,
  onOpenChange,
  title,
  description,
  shouldScaleBackground: _shouldScaleBackground = true,
  className,
  style,
  children,
  backdrop = true,
  modal,
  width,
  height,
  maxWidth,
  maxHeight,
  'data-refast-id': dataRefastId,
  ...props
}: DrawerProps & { 'data-refast-id'?: string }) {
  const { open, handleOpenChange, wrapperRef } = useBoundOverlay({
    id,
    openProp,
    defaultOpen,
    onOpenChange,
  });

  const isModal = modal ?? backdrop;

  const contentStyle = {
    ...style,
    ...(width !== undefined && { width }),
    ...(height !== undefined && { height }),
    ...(maxWidth !== undefined ? { maxWidth } : (width !== undefined && { maxWidth: 'none' })),
    ...(maxHeight !== undefined ? { maxHeight } : (height !== undefined && { maxHeight: 'none' })),
  };

  const isCompositional = hasCompositionalChildren(
    children,
    new Set([DrawerContent, DrawerTrigger]),
    new Set(['DrawerContent', 'DrawerTrigger'])
  );

  const rootOpenProps = openProp === undefined ? { defaultOpen } : {};

  const renderContent = () => {
    if (isCompositional) {
      return (
        <DialogPrimitive.Root open={open} {...rootOpenProps} onOpenChange={handleOpenChange} modal={isModal}>
          {children}
        </DialogPrimitive.Root>
      );
    }
    return (
      <DialogPrimitive.Root open={open} {...rootOpenProps} onOpenChange={handleOpenChange} modal={isModal}>
        {/* Removed trigger usage as it is deprecated */}
        <DialogPrimitive.Portal>
          {backdrop && (
            <DialogPrimitive.Overlay
              className={cn(
                'fixed inset-0 z-50 bg-black/80',
                'data-[state=open]:animate-in data-[state=closed]:animate-out',
                'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0'
              )}
            />
          )}
          <DialogPrimitive.Content
            className={cn(
              'fixed inset-x-0 bottom-0 z-50 mt-24 rounded-t-[10px] border bg-background',
              className?.includes('grid') ? 'grid' : 'flex h-auto flex-col',
              'data-[state=open]:animate-in data-[state=closed]:animate-out',
              'data-[state=closed]:slide-out-to-bottom data-[state=open]:slide-in-from-bottom',
              !backdrop && 'shadow-2xl border-2',
              className
            )}
            style={contentStyle}
            onPointerDownOutside={(e) => {
              if (!isModal) {
                e.preventDefault();
              }
            }}
            onInteractOutside={(e) => {
              if (!isModal) {
                e.preventDefault();
              }
            }}
            {...props}
          >
            <div className="mx-auto mt-4 h-2 w-[100px] rounded-full bg-muted" />
            <div className="p-4">
              {title && (
                <DialogPrimitive.Title className="text-lg font-semibold text-foreground">
                  {title}
                </DialogPrimitive.Title>
              )}
              {description && (
                <DialogPrimitive.Description className="text-sm text-muted-foreground">
                  {description}
                </DialogPrimitive.Description>
              )}
            </div>
            <div className="p-4">{children}</div>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    );
  };

  return (
    <div id={id} ref={wrapperRef} style={{ display: 'contents' }} data-refast-id={dataRefastId}>
      <OverlayContext.Provider
        value={{
          backdrop,
          isModal,
          width,
          height,
          maxWidth,
          maxHeight,
          contentClassName: isCompositional ? className : undefined,
          contentStyle: isCompositional ? style : undefined,
        }}
      >
        {renderContent()}
      </OverlayContext.Provider>
    </div>
  );
}

// ============================================================================
// Drawer (Compositional API)
// ============================================================================

export interface DrawerTriggerProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function DrawerTrigger({
  id,
  asChild = true,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DrawerTriggerProps) {
  const singleChild = getSingleValidElement(children);
  const shouldUseAsChild = asChild && !!singleChild;

  return (
    <DialogPrimitive.Trigger
      asChild={shouldUseAsChild}
      className={className}
      {...(id !== undefined ? { id } : {})}
      {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
      {...props}
    >
      {shouldUseAsChild ? singleChild : children}
    </DialogPrimitive.Trigger>
  );
}

export interface DrawerContentProps extends BaseProps, ChildrenProp {
  style?: React.CSSProperties;
  width?: string;
  height?: string;
  maxWidth?: string;
  maxHeight?: string;
  'data-refast-id'?: string;
}

export function DrawerContent({
  id,
  className,
  style,
  width: contentWidth,
  height: contentHeight,
  maxWidth: contentMaxWidth,
  maxHeight: contentMaxHeight,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DrawerContentProps) {
  const {
    backdrop,
    isModal,
    width: contextWidth,
    height: contextHeight,
    maxWidth: contextMaxWidth,
    maxHeight: contextMaxHeight,
    contentClassName,
    contentStyle: contextStyle,
  } = React.useContext(OverlayContext);
  const width = contentWidth ?? contextWidth;
  const height = contentHeight ?? contextHeight;
  const maxWidth = contentMaxWidth ?? contextMaxWidth;
  const maxHeight = contentMaxHeight ?? contextMaxHeight;
  const mergedClassName = cn(contentClassName, className);

  const contentStyle = {
    ...contextStyle,
    ...style,
    ...(width !== undefined && { width }),
    ...(height !== undefined && { height }),
    ...(maxWidth !== undefined ? { maxWidth } : (width !== undefined && { maxWidth: 'none' })),
    ...(maxHeight !== undefined ? { maxHeight } : (height !== undefined && { maxHeight: 'none' })),
  };

  return (
    <DialogPrimitive.Portal>
      {backdrop && (
        <DialogPrimitive.Overlay
          className={cn(
            'fixed inset-0 z-50 bg-black/80',
            'data-[state=open]:animate-in data-[state=closed]:animate-out',
            'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0'
          )}
        />
      )}
      <DialogPrimitive.Content
        id={id}
        data-refast-id={dataRefastId}
        className={cn(
          'fixed inset-x-0 bottom-0 z-50 mt-24 rounded-t-[10px] border bg-background',
          mergedClassName?.includes('grid') ? 'grid' : 'flex h-auto flex-col',
          'data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:slide-out-to-bottom data-[state=open]:slide-in-from-bottom',
          !backdrop && 'shadow-2xl border-2',
          mergedClassName
        )}
        style={contentStyle}
        onPointerDownOutside={(e) => {
          if (!isModal) {
            e.preventDefault();
          }
        }}
        onInteractOutside={(e) => {
          if (!isModal) {
            e.preventDefault();
          }
        }}
        {...props}
      >
        <div className="mx-auto mt-4 h-2 w-[100px] rounded-full bg-muted" />
        <div className="p-4">{children}</div>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}

export interface DrawerHeaderProps extends BaseProps, ChildrenProp {
  'data-refast-id'?: string;
}

export function DrawerHeader({ id, className, children, 'data-refast-id': dataRefastId, ...props }: DrawerHeaderProps) {
  return <div id={id} data-refast-id={dataRefastId} className={cn('flex flex-col space-y-2 text-center sm:text-left', className)} {...props}>{children}</div>;
}

export interface DrawerFooterProps extends BaseProps, ChildrenProp {
  'data-refast-id'?: string;
}

export function DrawerFooter({ id, className, children, 'data-refast-id': dataRefastId, ...props }: DrawerFooterProps) {
  return <div id={id} data-refast-id={dataRefastId} className={cn('flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2', className)} {...props}>{children}</div>;
}

export interface DrawerTitleProps extends BaseProps, ChildrenProp {
  title?: string;
  'data-refast-id'?: string;
}

export function DrawerTitle({ id, title, className, children, 'data-refast-id': dataRefastId, ...props }: DrawerTitleProps) {
  return (
    <DialogPrimitive.Title id={id} data-refast-id={dataRefastId} className={cn('text-lg font-semibold text-foreground', className)} {...props}>
      {title || children}
    </DialogPrimitive.Title>
  );
}

export interface DrawerDescriptionProps extends BaseProps, ChildrenProp {
  description?: string;
  'data-refast-id'?: string;
}

export function DrawerDescription({ id, description, className, children, 'data-refast-id': dataRefastId, ...props }: DrawerDescriptionProps) {
  return (
    <DialogPrimitive.Description id={id} data-refast-id={dataRefastId} className={cn('text-sm text-muted-foreground', className)} {...props}>
      {description || children}
    </DialogPrimitive.Description>
  );
}

export interface DrawerCloseProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function DrawerClose({ id, asChild = true, className, children, 'data-refast-id': dataRefastId, ...props }: DrawerCloseProps) {
  const singleChild = getSingleValidElement(children);
  const shouldUseAsChild = asChild && !!singleChild;

  return (
    <DialogPrimitive.Close
      asChild={shouldUseAsChild}
      className={className}
      {...(id !== undefined ? { id } : {})}
      {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
      {...props}
    >
      {shouldUseAsChild ? singleChild : children}
    </DialogPrimitive.Close>
  );
}

// ============================================================================
// HoverCard
// ============================================================================

export interface HoverCardProps extends BaseProps, ChildrenProp {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  trigger?: React.ReactNode;
  openDelay?: number;
  closeDelay?: number;
  side?: 'top' | 'right' | 'bottom' | 'left';
  align?: 'start' | 'center' | 'end';
}

export function HoverCard({
  open,
  defaultOpen,
  onOpenChange,
  trigger,
  openDelay = 700,
  closeDelay = 300,
  side = 'bottom',
  align = 'center',
  className,
  children,
  ...props
}: HoverCardProps) {
  const rootOpenProps = open === undefined ? { defaultOpen } : {};
  const triggerElement = getSingleValidElement(trigger);

  const renderContent = () => {
    // Compositional API (when trigger is missing)
    if (!trigger && children && React.Children.count(children) > 0) {
      return (
        <HoverCardPrimitive.Root open={open} {...rootOpenProps} onOpenChange={onOpenChange} openDelay={openDelay} closeDelay={closeDelay}>
          {children}
        </HoverCardPrimitive.Root>
      );
    }

    // High-level wrapper
    return (
      <HoverCardPrimitive.Root open={open} {...rootOpenProps} onOpenChange={onOpenChange} openDelay={openDelay} closeDelay={closeDelay}>
        <HoverCardPrimitive.Trigger asChild={!!triggerElement}>
          {triggerElement ?? trigger}
        </HoverCardPrimitive.Trigger>
        <HoverCardPrimitive.Content
          side={side}
          align={align}
          sideOffset={4}
          className={cn(
            'z-50 w-64 rounded-md border bg-popover p-4 text-popover-foreground shadow-md outline-none',
            'data-[state=open]:animate-in data-[state=closed]:animate-out',
            'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
            'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
            'data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2',
            'data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2',
            className
          )}
          {...props}
        >
          {children}
        </HoverCardPrimitive.Content>
      </HoverCardPrimitive.Root>
    );
  };

  return (
    <OverlayContext.Provider value={{ side, align }}>
      {renderContent()}
    </OverlayContext.Provider>
  );
}

// ============================================================================
// Popover
// ============================================================================

export interface PopoverProps extends BaseProps, ChildrenProp {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  trigger?: React.ReactNode;
  side?: 'top' | 'right' | 'bottom' | 'left';
  align?: 'start' | 'center' | 'end';
}

export function Popover({
  id,
  open: openProp,
  defaultOpen = false,
  onOpenChange,
  trigger,
  side = 'bottom',
  align = 'center',
  className,
  style,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: PopoverProps & { 'data-refast-id'?: string }) {
  const { open, handleOpenChange, wrapperRef } = useBoundOverlay({
    id,
    openProp,
    defaultOpen,
    onOpenChange,
  });

  const rootOpenProps = openProp === undefined ? { defaultOpen } : {};
  const triggerElement = getSingleValidElement(trigger);

  const renderContent = () => {
    // Compositional API usage (when trigger is not provided prop)
    if (!trigger && children && React.Children.count(children) > 0) {
      return (
        <PopoverPrimitive.Root open={open} {...rootOpenProps} onOpenChange={handleOpenChange}>
          {children}
        </PopoverPrimitive.Root>
      );
    }

    // High-level wrapper
    return (
      <PopoverPrimitive.Root open={open} {...rootOpenProps} onOpenChange={handleOpenChange}>
        <PopoverPrimitive.Trigger asChild={!!triggerElement}>
          {triggerElement ?? trigger}
        </PopoverPrimitive.Trigger>
        <PopoverPrimitive.Portal>
          <PopoverPrimitive.Content
            side={side}
            align={align}
            sideOffset={4}
            className={cn(
              'z-50 w-72 rounded-md border bg-popover p-4 text-popover-foreground shadow-md outline-none',
              'data-[state=open]:animate-in data-[state=closed]:animate-out',
              'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
              'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
              'data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2',
              'data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2',
              className
            )}
            style={style}
            {...props}
          >
            {children}
            <PopoverPrimitive.Arrow className="fill-popover" />
          </PopoverPrimitive.Content>
        </PopoverPrimitive.Portal>
      </PopoverPrimitive.Root>
    );
  };

  return (
    <div id={id} ref={wrapperRef} style={{ display: 'contents' }} data-refast-id={dataRefastId}>
      <OverlayContext.Provider value={{ side, align }}>
        {renderContent()}
      </OverlayContext.Provider>
    </div>
  );
}

// ============================================================================
// HoverCard Compositional API
// ============================================================================

export interface HoverCardTriggerProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function HoverCardTrigger({
  id,
  asChild = true,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: HoverCardTriggerProps) {
  const singleChild = getSingleValidElement(children);
  const shouldUseAsChild = asChild && !!singleChild;

  return (
    <HoverCardPrimitive.Trigger
      asChild={shouldUseAsChild}
      className={className}
      {...(id !== undefined ? { id } : {})}
      {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
      {...props}
    >
      {shouldUseAsChild ? singleChild : children}
    </HoverCardPrimitive.Trigger>
  );
}

export interface HoverCardContentProps extends BaseProps, ChildrenProp {
  className?: string;
  side?: 'top' | 'right' | 'bottom' | 'left';
  align?: 'start' | 'center' | 'end';
  sideOffset?: number;
  'data-refast-id'?: string;
}

export function HoverCardContent({
  id,
  className,
  style,
  side: sideProp,
  align: alignProp,
  sideOffset: sideOffsetProp,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: HoverCardContentProps) {
  const context = React.useContext(OverlayContext);
  const side = sideProp ?? context.side ?? 'bottom';
  const align = alignProp ?? context.align ?? 'center';
  const sideOffset = sideOffsetProp ?? context.sideOffset ?? 4;

  return (
    <HoverCardPrimitive.Content
      id={id}
      data-refast-id={dataRefastId}
      side={side}
      align={align}
      sideOffset={sideOffset}
      className={cn(
        'z-50 w-64 rounded-md border bg-popover p-4 text-popover-foreground shadow-md outline-none',
        'data-[state=open]:animate-in data-[state=closed]:animate-out',
        'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
        'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
        'data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2',
        'data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2',
        className
      )}
      style={style}
      {...props}
    >
      {children}
    </HoverCardPrimitive.Content>
  );
}

// ============================================================================
// Popover Compositional API
// ============================================================================

export interface PopoverTriggerProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function PopoverTrigger({
  id,
  asChild = true,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: PopoverTriggerProps) {
  const singleChild = getSingleValidElement(children);
  const shouldUseAsChild = asChild && !!singleChild;

  return (
    <PopoverPrimitive.Trigger
      asChild={shouldUseAsChild}
      className={className}
      {...(id !== undefined ? { id } : {})}
      {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
      {...props}
    >
      {shouldUseAsChild ? singleChild : children}
    </PopoverPrimitive.Trigger>
  );
}

export interface PopoverContentProps extends BaseProps, ChildrenProp {
  className?: string;
  side?: 'top' | 'right' | 'bottom' | 'left';
  align?: 'start' | 'center' | 'end';
  sideOffset?: number;
  'data-refast-id'?: string;
}

export function PopoverContent({
  id,
  className,
  style,
  side: sideProp,
  align: alignProp,
  sideOffset: sideOffsetProp,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: PopoverContentProps) {
  const context = React.useContext(OverlayContext);
  const side = sideProp ?? context.side ?? 'bottom';
  const align = alignProp ?? context.align ?? 'center';
  const sideOffset = sideOffsetProp ?? context.sideOffset ?? 4;

  return (
    <PopoverPrimitive.Portal>
      <PopoverPrimitive.Content
        id={id}
        data-refast-id={dataRefastId}
        side={side}
        align={align}
        sideOffset={sideOffset}
        className={cn(
          'z-50 w-72 rounded-md border bg-popover p-4 text-popover-foreground shadow-md outline-none',
          'data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
          'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
          'data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2',
          'data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2',
          className
        )}
        style={style}
        {...props}
      >
        {children}
      </PopoverPrimitive.Content>
    </PopoverPrimitive.Portal>
  );
}

// ============================================================================
// DropdownMenu Components
// ============================================================================

import * as DropdownMenuPrimitive from '@radix-ui/react-dropdown-menu';

export interface DropdownMenuProps extends ChildrenProp {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
}

export function DropdownMenu({
  open,
  defaultOpen = false,
  onOpenChange,
  children,
}: DropdownMenuProps) {
  return (
    <DropdownMenuPrimitive.Root
      open={open ?? undefined}
      {...(open === undefined ? { defaultOpen } : {})}
      onOpenChange={onOpenChange}
    >
      {children}
    </DropdownMenuPrimitive.Root>
  );
}

export interface DropdownMenuTriggerProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function DropdownMenuTrigger({
  id,
  asChild = false,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: DropdownMenuTriggerProps) {
  const singleChild = getSingleValidElement(children);

  // When asChild is false, Radix renders its own button element
  if (asChild && singleChild) {
    return (
      <DropdownMenuPrimitive.Trigger
        asChild
        className={className}
        {...(id !== undefined ? { id } : {})}
        {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
        {...props}
      >
        {singleChild}
      </DropdownMenuPrimitive.Trigger>
    );
  }

  return (
    <DropdownMenuPrimitive.Trigger
      id={id}
      data-refast-id={dataRefastId}
      className={cn('inline-flex', className)}
      {...props}
    >
      {children}
    </DropdownMenuPrimitive.Trigger>
  );
}

export interface DropdownMenuContentProps extends BaseProps, ChildrenProp {
  side?: 'top' | 'right' | 'bottom' | 'left';
  sideOffset?: number;
  align?: 'start' | 'center' | 'end';
}

export function DropdownMenuContent({
  side = 'bottom',
  sideOffset = 4,
  align = 'start',
  className,
  children,
  ...props
}: DropdownMenuContentProps) {
  return (
    <DropdownMenuPrimitive.Portal>
      <DropdownMenuPrimitive.Content
        side={side}
        sideOffset={sideOffset}
        align={align}
        className={cn(
          'z-50 min-w-[8rem] overflow-hidden rounded-md border bg-popover p-1 text-popover-foreground shadow-md',
          'data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
          'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
          'data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2',
          'data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2',
          className
        )}
        {...props}
      >
        {children}
      </DropdownMenuPrimitive.Content>
    </DropdownMenuPrimitive.Portal>
  );
}

export interface DropdownMenuItemProps extends Omit<BaseProps, 'onSelect'>, ChildrenProp {
  icon?: string;
  shortcut?: string;
  disabled?: boolean;
  onSelect?: () => void;
}

export function DropdownMenuItem({
  icon,
  shortcut,
  disabled = false,
  onSelect,
  className,
  children,
  ...props
}: DropdownMenuItemProps) {
  return (
    <DropdownMenuPrimitive.Item
      disabled={disabled}
      onSelect={onSelect}
      className={cn(
        'relative flex cursor-default select-none items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none',
        'transition-colors focus:bg-accent focus:text-accent-foreground',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        className
      )}
      {...props}
    >
      {icon && <Icon name={icon} size={16} className="shrink-0" />}
      <span className="flex-1">{children}</span>
      {shortcut && (
        <span className="ml-auto text-xs tracking-widest text-muted-foreground">
          {shortcut}
        </span>
      )}
    </DropdownMenuPrimitive.Item>
  );
}

export interface DropdownMenuLabelProps extends BaseProps, ChildrenProp {
  inset?: boolean;
}

export function DropdownMenuLabel({
  inset = false,
  className,
  children,
  ...props
}: DropdownMenuLabelProps) {
  return (
    <DropdownMenuPrimitive.Label
      className={cn(
        'px-2 py-1.5 text-sm font-semibold',
        inset && 'pl-8',
        className
      )}
      {...props}
    >
      {children}
    </DropdownMenuPrimitive.Label>
  );
}

export interface DropdownMenuSeparatorProps extends BaseProps {}

export function DropdownMenuSeparator({
  className,
  ...props
}: DropdownMenuSeparatorProps) {
  return (
    <DropdownMenuPrimitive.Separator
      className={cn('-mx-1 my-1 h-px bg-muted', className)}
      {...props}
    />
  );
}

export interface DropdownMenuCheckboxItemProps extends ChildrenProp {
  checked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  className?: string;
}

export function DropdownMenuCheckboxItem({
  checked = false,
  onCheckedChange,
  disabled = false,
  className,
  children,
}: DropdownMenuCheckboxItemProps) {
  return (
    <DropdownMenuPrimitive.CheckboxItem
      checked={checked}
      onCheckedChange={onCheckedChange}
      disabled={disabled}
      className={cn(
        'relative flex cursor-default select-none items-center rounded-sm py-1.5 pl-8 pr-2 text-sm outline-none',
        'transition-colors focus:bg-accent focus:text-accent-foreground',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        className
      )}
    >
      <span className="absolute left-2 flex h-3.5 w-3.5 items-center justify-center">
        <DropdownMenuPrimitive.ItemIndicator>
          <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <polyline points="20 6 9 17 4 12" />
          </svg>
        </DropdownMenuPrimitive.ItemIndicator>
      </span>
      {children}
    </DropdownMenuPrimitive.CheckboxItem>
  );
}

export interface DropdownMenuRadioGroupProps extends BaseProps, ChildrenProp {
  value?: string;
  onValueChange?: (value: string) => void;
}

export function DropdownMenuRadioGroup({
  value,
  onValueChange,
  className,
  children,
  ...props
}: DropdownMenuRadioGroupProps) {
  return (
    <DropdownMenuPrimitive.RadioGroup
      value={value}
      onValueChange={onValueChange}
      className={className}
      {...props}
    >
      {children}
    </DropdownMenuPrimitive.RadioGroup>
  );
}

export interface DropdownMenuRadioItemProps extends ChildrenProp {
  value: string;
  className?: string;
}

export function DropdownMenuRadioItem({
  value,
  className,
  children,
}: DropdownMenuRadioItemProps) {
  return (
    <DropdownMenuPrimitive.RadioItem
      value={value}
      className={cn(
        'relative flex cursor-default select-none items-center rounded-sm py-1.5 pl-8 pr-2 text-sm outline-none',
        'transition-colors focus:bg-accent focus:text-accent-foreground',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        className
      )}
    >
      <span className="absolute left-2 flex h-3.5 w-3.5 items-center justify-center">
        <DropdownMenuPrimitive.ItemIndicator>
          <svg xmlns="http://www.w3.org/2000/svg" width="8" height="8" viewBox="0 0 24 24" fill="currentColor">
            <circle cx="12" cy="12" r="10" />
          </svg>
        </DropdownMenuPrimitive.ItemIndicator>
      </span>
      {children}
    </DropdownMenuPrimitive.RadioItem>
  );
}

export interface DropdownMenuSubProps extends ChildrenProp {}

export function DropdownMenuSub({
  children,
}: DropdownMenuSubProps) {
  return (
    <DropdownMenuPrimitive.Sub>
      {children}
    </DropdownMenuPrimitive.Sub>
  );
}

export interface DropdownMenuSubTriggerProps extends BaseProps, ChildrenProp {
  inset?: boolean;
  icon?: string;
}

export function DropdownMenuSubTrigger({
  inset = false,
  icon,
  className,
  children,
  ...props
}: DropdownMenuSubTriggerProps) {
  return (
    <DropdownMenuPrimitive.SubTrigger
      className={cn(
        'flex cursor-default select-none items-center rounded-sm px-2 py-1.5 text-sm outline-none',
        'focus:bg-accent data-[state=open]:bg-accent',
        inset && 'pl-8',
        className
      )}
      {...props}
    >
      {icon && <Icon name={icon} size={16} className="shrink-0" />}
      {children}
      <svg className="ml-auto h-4 w-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <polyline points="9 18 15 12 9 6" />
      </svg>
    </DropdownMenuPrimitive.SubTrigger>
  );
}

export interface DropdownMenuSubContentProps extends BaseProps, ChildrenProp {}

export function DropdownMenuSubContent({
  className,
  children,
  ...props
}: DropdownMenuSubContentProps) {
  return (
    <DropdownMenuPrimitive.Portal>
      <DropdownMenuPrimitive.SubContent
        className={cn(
          'z-50 min-w-[8rem] overflow-hidden rounded-md border bg-popover p-1 text-popover-foreground shadow-lg',
          'data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
          'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
          'data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2',
          'data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2',
          className
        )}
        {...props}
      >
        {children}
      </DropdownMenuPrimitive.SubContent>
    </DropdownMenuPrimitive.Portal>
  );
}

// ============================================================================
// ContextMenu Components
// ============================================================================

import * as ContextMenuPrimitive from '@radix-ui/react-context-menu';

export interface ContextMenuProps extends ChildrenProp {
  className?: string;
}

export function ContextMenu({
  children,
}: ContextMenuProps) {
  return (
    <ContextMenuPrimitive.Root>
      {children}
    </ContextMenuPrimitive.Root>
  );
}

export interface ContextMenuTriggerProps extends BaseProps, ChildrenProp {
  asChild?: boolean;
  'data-refast-id'?: string;
}

export function ContextMenuTrigger({
  id,
  asChild = false,
  className,
  children,
  'data-refast-id': dataRefastId,
  ...props
}: ContextMenuTriggerProps) {
  const singleChild = getSingleValidElement(children);

  // Context menu trigger usually wraps a larger area for right-click
  if (asChild && singleChild) {
    return (
      <ContextMenuPrimitive.Trigger
        asChild
        className={className}
        {...(id !== undefined ? { id } : {})}
        {...(dataRefastId !== undefined ? { 'data-refast-id': dataRefastId } : {})}
        {...props}
      >
        {singleChild}
      </ContextMenuPrimitive.Trigger>
    );
  }

  return (
    <ContextMenuPrimitive.Trigger id={id} data-refast-id={dataRefastId} className={className} {...props}>
      {children}
    </ContextMenuPrimitive.Trigger>
  );
}

export interface ContextMenuContentProps extends BaseProps, ChildrenProp {}

export function ContextMenuContent({
  className,
  children,
  ...props
}: ContextMenuContentProps) {
  return (
    <ContextMenuPrimitive.Portal>
      <ContextMenuPrimitive.Content
        className={cn(
          'z-50 min-w-[8rem] overflow-hidden rounded-md border bg-popover p-1 text-popover-foreground shadow-md',
          'animate-in fade-in-80 data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
          'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
          className
        )}
        {...props}
      >
        {children}
      </ContextMenuPrimitive.Content>
    </ContextMenuPrimitive.Portal>
  );
}

export interface ContextMenuItemProps extends Omit<BaseProps, 'onSelect'>, ChildrenProp {
  icon?: string;
  shortcut?: string;
  disabled?: boolean;
  onSelect?: () => void;
}

export function ContextMenuItem({
  icon,
  shortcut,
  disabled = false,
  onSelect,
  className,
  children,
  ...props
}: ContextMenuItemProps) {
  return (
    <ContextMenuPrimitive.Item
      disabled={disabled}
      onSelect={onSelect}
      className={cn(
        'relative flex cursor-default select-none items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none',
        'transition-colors focus:bg-accent focus:text-accent-foreground',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        className
      )}
      {...props}
    >
      {icon && <Icon name={icon} size={16} className="shrink-0" />}
      <span className="flex-1">{children}</span>
      {shortcut && (
        <span className="ml-auto text-xs tracking-widest text-muted-foreground">
          {shortcut}
        </span>
      )}
    </ContextMenuPrimitive.Item>
  );
}

export interface ContextMenuSeparatorProps extends BaseProps {}

export function ContextMenuSeparator({
  className,
  ...props
}: ContextMenuSeparatorProps) {
  return (
    <ContextMenuPrimitive.Separator
      className={cn('-mx-1 my-1 h-px bg-muted', className)}
      {...props}
    />
  );
}

export interface ContextMenuCheckboxItemProps extends ChildrenProp {
  checked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  className?: string;
}

export function ContextMenuCheckboxItem({
  checked = false,
  onCheckedChange,
  disabled = false,
  className,
  children,
}: ContextMenuCheckboxItemProps) {
  return (
    <ContextMenuPrimitive.CheckboxItem
      checked={checked}
      onCheckedChange={onCheckedChange}
      disabled={disabled}
      className={cn(
        'relative flex cursor-default select-none items-center rounded-sm py-1.5 pl-8 pr-2 text-sm outline-none',
        'transition-colors focus:bg-accent focus:text-accent-foreground',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        className
      )}
    >
      <span className="absolute left-2 flex h-3.5 w-3.5 items-center justify-center">
        <ContextMenuPrimitive.ItemIndicator>
          <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <polyline points="20 6 9 17 4 12" />
          </svg>
        </ContextMenuPrimitive.ItemIndicator>
      </span>
      {children}
    </ContextMenuPrimitive.CheckboxItem>
  );
}

// ============================================================================
// Export all
// ============================================================================

export const OverlayComponents = {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
  DialogAction,
  DialogCancel,
  Sheet,
  SheetTrigger,
  SheetContent,
  SheetHeader,
  SheetFooter,
  SheetTitle,
  SheetDescription,
  SheetClose,
  Drawer,
  DrawerTrigger,
  DrawerContent,
  DrawerHeader,
  DrawerFooter,
  DrawerTitle,
  DrawerDescription,
  DrawerClose,
  HoverCard,
  HoverCardTrigger,
  HoverCardContent,
  Popover,
  PopoverTrigger,
  PopoverContent,
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuCheckboxItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSub,
  DropdownMenuSubTrigger,
  DropdownMenuSubContent,
  ContextMenu,
  ContextMenuTrigger,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuCheckboxItem,
};
