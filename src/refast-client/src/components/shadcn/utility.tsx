/**
 * Utility Components using Radix UI primitives
 * Separator, AspectRatio, ScrollArea, Collapsible, Carousel, Resizable, InputOTP
 */

import * as React from 'react';
import * as SeparatorPrimitive from '@radix-ui/react-separator';
import * as AspectRatioPrimitive from '@radix-ui/react-aspect-ratio';
import * as ScrollAreaPrimitive from '@radix-ui/react-scroll-area';
import * as CollapsiblePrimitive from '@radix-ui/react-collapsible';
import * as ResizablePrimitive from "react-resizable-panels";
import type { ImperativePanelHandle } from "react-resizable-panels";
import { GripVertical } from "lucide-react";
import useEmblaCarousel from 'embla-carousel-react';
import { cn, type ComponentSize, getIconSize } from '../../utils';
import type { BaseProps, ChildrenProp } from './types';

// ============================================================================
// Separator
// ============================================================================

export interface SeparatorProps extends BaseProps {
  orientation?: 'horizontal' | 'vertical';
  decorative?: boolean;
}

export function Separator({
  orientation = 'horizontal',
  decorative = true,
  className,
  ...props
}: SeparatorProps) {
  return (
    <SeparatorPrimitive.Root
      decorative={decorative}
      orientation={orientation}
      className={cn(
        'shrink-0 bg-border',
        orientation === 'horizontal' ? 'h-[1px] w-full' : 'h-full w-[1px]',
        className
      )}
      {...props}
    />
  );
}

// ============================================================================
// AspectRatio
// ============================================================================

export interface AspectRatioProps extends BaseProps, ChildrenProp {
  ratio?: number;
}

export function AspectRatio({
  ratio = 16 / 9,
  className,
  children,
  ...props
}: AspectRatioProps) {
  return (
    <AspectRatioPrimitive.Root ratio={ratio} className={className} {...props}>
      {children}
    </AspectRatioPrimitive.Root>
  );
}

// ============================================================================
// ScrollArea
// ============================================================================

export interface ScrollAreaProps extends BaseProps {
  children?: React.ReactNode;
  type?: 'auto' | 'always' | 'scroll' | 'hover';
  scrollHideDelay?: number;
  dir?: 'ltr' | 'rtl';
  stickToBottom?: boolean;
  scrollDirection?: 'both' | 'vertical' | 'horizontal';
}

export function ScrollArea({
  type = 'hover',
  scrollHideDelay = 600,
  className,
  children,
  stickToBottom = false,
  scrollDirection = 'both',
  ...props
}: ScrollAreaProps) {
  const viewportRef = React.useRef<HTMLDivElement>(null);
  const isSticky = React.useRef(true);

  // After every render: if sticky, scroll the viewport to the bottom.
  React.useEffect(() => {
    if (!stickToBottom || !viewportRef.current) return;
    if (isSticky.current) {
      viewportRef.current.scrollTop = viewportRef.current.scrollHeight;
    }
  });

  const handleScroll = React.useCallback(() => {
    const el = viewportRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    isSticky.current = distanceFromBottom <= 8;
  }, []);

  return (
    <ScrollAreaPrimitive.Root
      type={type}
      scrollHideDelay={scrollHideDelay}
      className={cn('relative overflow-hidden', className)}
      {...props}
    >
      <ScrollAreaPrimitive.Viewport
        ref={viewportRef}
        onScroll={stickToBottom ? handleScroll : undefined}
        className={cn(
          'h-full w-full rounded-[inherit]',
          scrollDirection === 'vertical' && 'overflow-x-hidden [&>div]:!block',
          scrollDirection === 'horizontal' && 'overflow-y-hidden'
        )}
      >
        {children}
      </ScrollAreaPrimitive.Viewport>
      {(scrollDirection === 'both' || scrollDirection === 'vertical') && (
        <ScrollAreaPrimitive.Scrollbar
          orientation="vertical"
          className={cn(
            'flex touch-none select-none transition-colors',
            'h-full w-2.5 border-l border-l-transparent p-[1px]'
          )}
        >
          <ScrollAreaPrimitive.Thumb
            className={cn(
              'relative flex-1 rounded-full bg-foreground/25 hover:bg-foreground/40 transition-colors',
              'before:absolute before:left-1/2 before:top-1/2',
              'before:h-full before:min-h-[44px] before:w-full before:min-w-[44px]',
              'before:-translate-x-1/2 before:-translate-y-1/2 before:content-[""]'
            )}
          />
        </ScrollAreaPrimitive.Scrollbar>
      )}
      {(scrollDirection === 'both' || scrollDirection === 'horizontal') && (
        <ScrollAreaPrimitive.Scrollbar
          orientation="horizontal"
          className={cn(
            'flex touch-none select-none transition-colors',
            'h-2.5 flex-col border-t border-t-transparent p-[1px]'
          )}
        >
          <ScrollAreaPrimitive.Thumb
            className={cn(
              'relative flex-1 rounded-full bg-foreground/25 hover:bg-foreground/40 transition-colors',
              'before:absolute before:left-1/2 before:top-1/2',
              'before:h-full before:min-h-[44px] before:w-full before:min-w-[44px]',
              'before:-translate-x-1/2 before:-translate-y-1/2 before:content-[""]'
            )}
          />
        </ScrollAreaPrimitive.Scrollbar>
      )}
      {scrollDirection === 'both' && <ScrollAreaPrimitive.Corner />}
    </ScrollAreaPrimitive.Root>
  );
}

// ============================================================================
// Collapsible
// ============================================================================

export interface CollapsibleProps
  extends React.ComponentPropsWithoutRef<typeof CollapsiblePrimitive.Root> {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  disabled?: boolean;
  className?: string;
}

export const Collapsible = React.forwardRef<
  React.ComponentRef<typeof CollapsiblePrimitive.Root>,
  CollapsibleProps
>(({ id, open: openProp, defaultOpen, onOpenChange, children, ...props }, ref) => {
  const isControlled = openProp !== undefined;
  const [localOpen, setLocalOpen] = React.useState(defaultOpen ?? false);
  const open = isControlled ? openProp : localOpen;

  const openRef = React.useRef(open);
  openRef.current = open;

  const handleOpenChange = React.useCallback((nextOpen: boolean) => {
    if (!isControlled) {
      setLocalOpen(nextOpen);
    }
    onOpenChange?.(nextOpen);
  }, [isControlled, onOpenChange]);

  const wrapperRef = React.useRef<HTMLDivElement>(null);

  React.useImperativeHandle(ref, () => wrapperRef.current!);

  React.useEffect(() => {
    if (!id) return;
    const el = document.getElementById(id) || wrapperRef.current;
    if (!el) return;

    // Ensure the actual DOM id matches so that document.getElementById(id) works
    if (el.id !== id) {
      el.id = id;
    }

    (el as any).collapse = () => handleOpenChange(false);
    (el as any).expand = () => handleOpenChange(true);
    (el as any).toggle = () => handleOpenChange(!openRef.current);

    return () => {
      delete (el as any).collapse;
      delete (el as any).expand;
      delete (el as any).toggle;
    };
  }, [id, handleOpenChange]);

  return (
    <CollapsiblePrimitive.Root
      ref={wrapperRef}
      id={id}
      open={open}
      onOpenChange={handleOpenChange}
      {...props}
    >
      {children}
    </CollapsiblePrimitive.Root>
  );
});
Collapsible.displayName = 'Collapsible';

export interface CollapsibleTriggerProps
  extends React.ComponentPropsWithoutRef<typeof CollapsiblePrimitive.Trigger> {
  asChild?: boolean;
  ref?: React.Ref<React.ComponentRef<typeof CollapsiblePrimitive.Trigger>>;
}

export function CollapsibleTrigger({ children, ref, ...props }: CollapsibleTriggerProps) {
  // Unwrap single child array if present (fixes Radix Slot issue with internal renderer)
  const child =
    Array.isArray(children) && children.length === 1 ? children[0] : children;

  return (
    <CollapsiblePrimitive.Trigger ref={ref} {...props}>
      {child}
    </CollapsiblePrimitive.Trigger>
  );
}
CollapsibleTrigger.displayName = CollapsiblePrimitive.Trigger.displayName;

interface CollapsibleContentProps extends React.ComponentPropsWithoutRef<typeof CollapsiblePrimitive.Content> {
  ref?: React.Ref<React.ComponentRef<typeof CollapsiblePrimitive.Content>>;
}

export function CollapsibleContent({ className, children, ref, ...props }: CollapsibleContentProps) {
  return (
    <CollapsiblePrimitive.Content
      ref={ref}
      className={cn(
        'data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down overflow-hidden',
        className
      )}
      {...props}
    >
      {children}
    </CollapsiblePrimitive.Content>
  );
}
CollapsibleContent.displayName =
  CollapsiblePrimitive.Content.displayName;

// ============================================================================
// Carousel
// ============================================================================

type CarouselApi = ReturnType<typeof useEmblaCarousel>[1];

interface CarouselContextType {
  carouselRef: ReturnType<typeof useEmblaCarousel>[0];
  api: CarouselApi;
  scrollPrev: () => void;
  scrollNext: () => void;
  canScrollPrev: boolean;
  canScrollNext: boolean;
  orientation: 'horizontal' | 'vertical';
}

const CarouselContext = React.createContext<CarouselContextType | null>(null);

function useCarousel() {
  const context = React.useContext(CarouselContext);
  if (!context) {
    throw new Error('useCarousel must be used within a <Carousel />');
  }
  return context;
}

export interface CarouselProps extends BaseProps, ChildrenProp {
  orientation?: 'horizontal' | 'vertical';
  opts?: Parameters<typeof useEmblaCarousel>[0];
  loop?: boolean;
}

export function Carousel({
  orientation = 'horizontal',
  opts,
  loop = false,
  className,
  children,
  ...props
}: CarouselProps) {
  const [carouselRef, api] = useEmblaCarousel({
    ...opts,
    axis: orientation === 'horizontal' ? 'x' : 'y',
    loop,
  });
  const [canScrollPrev, setCanScrollPrev] = React.useState(false);
  const [canScrollNext, setCanScrollNext] = React.useState(false);

  const onSelect = React.useCallback((api: CarouselApi) => {
    if (!api) return;
    setCanScrollPrev(api.canScrollPrev());
    setCanScrollNext(api.canScrollNext());
  }, []);

  const scrollPrev = React.useCallback(() => {
    api?.scrollPrev();
  }, [api]);

  const scrollNext = React.useCallback(() => {
    api?.scrollNext();
  }, [api]);

  React.useEffect(() => {
    if (!api) return;
    onSelect(api);
    api.on('reInit', onSelect);
    api.on('select', onSelect);
    return () => {
      api.off('reInit', onSelect);
      api.off('select', onSelect);
    };
  }, [api, onSelect]);

  return (
    <CarouselContext.Provider
      value={{
        carouselRef,
        api,
        scrollPrev,
        scrollNext,
        canScrollPrev,
        canScrollNext,
        orientation,
      }}
    >
      <div
        className={cn('relative', orientation === 'vertical' && 'min-h-64', className)}
        role="region"
        aria-roledescription="carousel"
        {...props}
      >
        {children}
      </div>
    </CarouselContext.Provider>
  );
}

export interface CarouselContentProps extends BaseProps, ChildrenProp {}

export function CarouselContent({
  className,
  children,
  ...props
}: CarouselContentProps) {
  const { carouselRef, orientation } = useCarousel();

  return (
    <div ref={carouselRef} className={cn('overflow-hidden h-full')}>
      <div className={cn('flex h-full', orientation === 'vertical' ? 'flex-col' : '-ml-4', className)} {...props}>
        {children}
      </div>
    </div>
  );
}

export interface CarouselItemProps extends BaseProps, ChildrenProp {}

export function CarouselItem({
  className,
  children,
  ...props
}: CarouselItemProps) {
  return (
    <div
      role="group"
      aria-roledescription="slide"
      className={cn(
        'min-w-0 shrink-0 grow-0 basis-full',
        'h-full flex items-center justify-center',
        className
      )}
      {...props}
    >
      {children}
    </div>
  );
}

export interface CarouselPreviousProps extends BaseProps {
  onClick?: () => void;
}

export function CarouselPrevious({
  className,
  onClick,
  ...props
}: CarouselPreviousProps) {
  const { scrollPrev, canScrollPrev, orientation } = useCarousel();

  return (
    <button
      type="button"
      className={cn(
        'absolute z-10',
        orientation === 'vertical'
          ? 'top-2 left-1/2 -translate-x-1/2'
          : 'left-2 top-1/2 -translate-y-1/2',
        'inline-flex h-8 w-8 items-center justify-center rounded-full',
        'border bg-background shadow-sm',
        'disabled:pointer-events-none disabled:opacity-50',
        'hover:bg-accent hover:text-accent-foreground',
        className
      )}
      disabled={!canScrollPrev}
      onClick={() => {
        scrollPrev();
        onClick?.();
      }}
      {...props}
    >
      {orientation === 'vertical' ? (
        <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4">
          <polyline points="18 15 12 9 6 15" />
        </svg>
      ) : (
        <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4">
          <polyline points="15 18 9 12 15 6" />
        </svg>
      )}
      <span className="sr-only">Previous slide</span>
    </button>
  );
}

export interface CarouselNextProps extends BaseProps {
  onClick?: () => void;
}

export function CarouselNext({
  className,
  onClick,
  ...props
}: CarouselNextProps) {
  const { scrollNext, canScrollNext, orientation } = useCarousel();

  return (
    <button
      type="button"
      className={cn(
        'absolute z-10',
        orientation === 'vertical'
          ? 'bottom-2 left-1/2 -translate-x-1/2'
          : 'right-2 top-1/2 -translate-y-1/2',
        'inline-flex h-8 w-8 items-center justify-center rounded-full',
        'border bg-background shadow-sm',
        'disabled:pointer-events-none disabled:opacity-50',
        'hover:bg-accent hover:text-accent-foreground',
        className
      )}
      disabled={!canScrollNext}
      onClick={() => {
        scrollNext();
        onClick?.();
      }}
      {...props}
    >
      {orientation === 'vertical' ? (
        <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4">
          <polyline points="6 9 12 15 18 9" />
        </svg>
      ) : (
        <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4">
          <polyline points="9 18 15 12 9 6" />
        </svg>
      )}
      <span className="sr-only">Next slide</span>
    </button>
  );
}

// ============================================================================
// Resizable
// ============================================================================

export interface ResizablePanelGroupProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  direction?: 'horizontal' | 'vertical';
  onLayout?: (sizes: number[]) => void;
  autoSaveId?: string | null;
  keyboardResizeBy?: number | null;
  storage?: object;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

export function ResizablePanelGroup({
  className,
  direction = 'horizontal',
  ...props
}: ResizablePanelGroupProps) {
  return (
    <ResizablePrimitive.PanelGroup
      className={cn(
        "flex h-full w-full data-[panel-group-direction=vertical]:flex-col",
        className
      )}
      direction={direction as 'horizontal' | 'vertical'}
      {...(props as object)}
    />
  )
}

export interface ResizablePanelProps
  extends React.ComponentProps<typeof ResizablePrimitive.Panel> {
  defaultSize?: number;
  minSize?: number;
  maxSize?: number;
  collapsible?: boolean;
  collapsedSize?: number;
  onCollapse?: () => void;
  onExpand?: () => void;
  onResize?: (size: number) => void;
  className?: string;
}

export function ResizablePanel({
  className,
  defaultSize,
  minSize,
  maxSize,
  id,
  ...props
}: ResizablePanelProps) {
  const panelRef = React.useRef<ImperativePanelHandle>(null);

  // Attach imperative methods to the panel's DOM element so they can be
  // called via ctx.bound_js(id, "collapse") / ctx.call_bound_js(id, "resize", 30)
  React.useEffect(() => {
    if (!id) return;
    const el = document.getElementById(id) || document.querySelector(`[data-panel-id="${id}"]`);
    if (!el) return;

    // Ensure the actual DOM id matches so that document.getElementById(id) works
    if (el.id !== id) {
      el.id = id;
    }

    (el as any).collapse = () => panelRef.current?.collapse();
    (el as any).expand = (minSizeArg?: number) => panelRef.current?.expand(minSizeArg);
    (el as any).resize = (size: number) => panelRef.current?.resize(size);
    (el as any).getSize = () => panelRef.current?.getSize();
    (el as any).isCollapsed = () => panelRef.current?.isCollapsed();
    (el as any).isExpanded = () => panelRef.current?.isExpanded();

    return () => {
      delete (el as any).collapse;
      delete (el as any).expand;
      delete (el as any).resize;
      delete (el as any).getSize;
      delete (el as any).isCollapsed;
      delete (el as any).isExpanded;
    };
  }, [id]);

  // Convert nulls (from Python None) to undefined so library defaults apply
  return (
    <ResizablePrimitive.Panel
      id={id}
      className={cn(className)}
      defaultSize={defaultSize ?? undefined}
      minSize={minSize ?? undefined}
      maxSize={maxSize ?? undefined}
      {...props}
      ref={panelRef}
    />
  )
}

export type ResizableHandleProps = React.ComponentProps<typeof ResizablePrimitive.PanelResizeHandle> & {
  withHandle?: boolean;
  className?: string;
}

export function ResizableHandle({
  withHandle,
  className,
  ...props
}: ResizableHandleProps) {
  return (
    <ResizablePrimitive.PanelResizeHandle
      className={cn(
        "relative flex w-px items-center justify-center bg-border after:absolute after:inset-y-0 after:left-1/2 after:w-1 after:-translate-x-1/2 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring focus-visible:ring-offset-1 data-[panel-group-direction=vertical]:h-px data-[panel-group-direction=vertical]:w-full data-[panel-group-direction=vertical]:after:left-0 data-[panel-group-direction=vertical]:after:h-1 data-[panel-group-direction=vertical]:after:w-full data-[panel-group-direction=vertical]:after:-translate-y-1/2 data-[panel-group-direction=vertical]:after:translate-x-0 [&[data-panel-group-direction=vertical]>div]:rotate-90",
        className
      )}
      {...props}
    >
      {withHandle && (
        <div className="z-10 flex h-4 w-3 items-center justify-center rounded-sm border bg-border">
          <GripVertical className="h-2.5 w-2.5" />
        </div>
      )}
    </ResizablePrimitive.PanelResizeHandle>
  )
}

// ============================================================================
// InputOTP
// ============================================================================

export interface InputOTPProps {
  className?: string;
  maxLength?: number;
  value?: string;
  onChange?: (value: string) => void;
  disabled?: boolean;
  pattern?: string;
  autoFocus?: boolean;
}

function toOtpSlots(val: string | undefined, length: number): string[] {
  const safeVal = typeof val === 'string' ? val.slice(0, length) : '';
  const chars = safeVal.split('');
  return chars.concat(Array(Math.max(0, length - chars.length)).fill(''));
}

export function InputOTP({
  maxLength = 6,
  value = '',
  onChange,
  disabled,
  pattern = '^[0-9]+$',
  autoFocus,
  className,
}: InputOTPProps) {
  const safeMaxLength =
    typeof maxLength === 'number' && Number.isFinite(maxLength)
      ? Math.max(0, Math.floor(maxLength))
      : 6;

  const compiledPattern = React.useMemo(() => {
    if (!pattern) return null;
    try {
      return new RegExp(pattern);
    } catch {
      return null;
    }
  }, [pattern]);

  const inputRefs = React.useRef<(HTMLInputElement | null)[]>([]);
  const [values, setValues] = React.useState<string[]>(() =>
    toOtpSlots(value, safeMaxLength)
  );

  // Keep slots synchronized when controlled `value` or `maxLength` changes
  React.useEffect(() => {
    setValues(toOtpSlots(value, safeMaxLength));
  }, [value, safeMaxLength]);

  const handleChange = (index: number, newValue: string) => {
    if (index < 0 || index >= safeMaxLength) return;
    if (newValue && compiledPattern && !compiledPattern.test(newValue)) return;

    const newValues = [...values];
    newValues[index] = newValue.slice(-1);
    setValues(newValues);

    const combinedValue = newValues.join('').slice(0, safeMaxLength);
    onChange?.(combinedValue);

    // Move to next input
    if (newValue && index < safeMaxLength - 1) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (index: number, e: React.KeyboardEvent) => {
    if (e.key === 'Backspace' && !values[index] && index > 0) {
      inputRefs.current[index - 1]?.focus();
    }
    if (e.key === 'ArrowLeft' && index > 0) {
      inputRefs.current[index - 1]?.focus();
    }
    if (e.key === 'ArrowRight' && index < safeMaxLength - 1) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handlePaste = (e: React.ClipboardEvent) => {
    e.preventDefault();
    if (safeMaxLength === 0) return;
    const pastedData = e.clipboardData.getData('text').slice(0, safeMaxLength);

    if (!compiledPattern || compiledPattern.test(pastedData)) {
      const newValues = toOtpSlots(pastedData, safeMaxLength);
      setValues(newValues);
      onChange?.(pastedData);
      inputRefs.current[Math.min(pastedData.length, safeMaxLength - 1)]?.focus();
    }
  };

  return (
    <div
      className={cn('flex items-center gap-2', className)}
    >
      {Array.from({ length: safeMaxLength }).map((_, index) => (
        <React.Fragment key={index}>
          <input
            ref={el => {
              (inputRefs.current[index] = el);
            }}
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            disabled={disabled}
            autoFocus={autoFocus && index === 0}
            value={values[index] ?? ''}
            onChange={(e) => handleChange(index, e.target.value)}
            onKeyDown={(e) => handleKeyDown(index, e)}
            onPaste={handlePaste}
            className={cn(
              'h-10 w-10 text-center text-sm font-medium',
              'rounded-md border border-input bg-background',
              'ring-offset-background transition-all',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
              'disabled:cursor-not-allowed disabled:opacity-50'
            )}
          />
          {index === 2 && safeMaxLength > 3 && (
            <div className="text-muted-foreground">-</div>
          )}
        </React.Fragment>
      ))}
    </div>
  );
}

export interface InputOTPGroupProps extends BaseProps, ChildrenProp {}

export function InputOTPGroup({
  className,
  children,
  ...props
}: InputOTPGroupProps) {
  return (
    <div className={cn('flex items-center', className)} {...props}>
      {children}
    </div>
  );
}

export interface InputOTPSlotProps extends BaseProps {
  index: number;
  char?: string;
  hasFakeCaret?: boolean;
  isActive?: boolean;
}

export function InputOTPSlot({
  index,
  char,
  hasFakeCaret,
  isActive,
  className,
  ...props
}: InputOTPSlotProps) {
  return (
    <div
      className={cn(
        'relative flex h-10 w-10 items-center justify-center',
        'border-y border-r border-input text-sm transition-all',
        'first:rounded-l-md first:border-l last:rounded-r-md',
        isActive && 'z-10 ring-2 ring-ring ring-offset-background',
        className
      )}
      {...props}
    >
      {char}
      {hasFakeCaret && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="h-4 w-px animate-caret-blink bg-foreground duration-1000" />
        </div>
      )}
    </div>
  );
}

export interface InputOTPSeparatorProps extends BaseProps {}

export function InputOTPSeparator({
  className,
  ...props
}: InputOTPSeparatorProps) {
  return (
    <div
      role="separator"
      className={cn('flex items-center text-muted-foreground', className)}
      {...props}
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
        <circle cx="12" cy="12" r="1" />
      </svg>
    </div>
  );
}

// ============================================================================
// ThemeSwitcher
// ============================================================================

type Theme = 'light' | 'dark' | 'system';

type DropdownSide = 'top' | 'bottom';

export interface ThemeSwitcherProps extends Omit<BaseProps, 'onChange'> {
  defaultTheme?: Theme;
  storageKey?: string;
  showSystemOption?: boolean;
  mode?: 'toggle' | 'dropdown';
  onChange?: (theme: Theme) => void;
  variant?: 'default' | 'secondary' | 'destructive' | 'outline' | 'ghost';
  size?: ComponentSize;
}

function resolveDropdownSide(
  container: HTMLDivElement | null,
  requiredSpace: number
): DropdownSide {
  if (!container || typeof window === 'undefined') {
    return 'bottom';
  }

  const rect = container.getBoundingClientRect();
  const spaceBelow = window.innerHeight - rect.bottom;
  const spaceAbove = rect.top;

  if (spaceBelow < requiredSpace && spaceAbove > spaceBelow) {
    return 'top';
  }

  return 'bottom';
}

interface ThemeIconProps {
  className?: string;
  size?: number;
}

// Sun icon component
function SunIcon({ className, size = 16 }: ThemeIconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2" />
      <path d="M12 20v2" />
      <path d="m4.93 4.93 1.41 1.41" />
      <path d="m17.66 17.66 1.41 1.41" />
      <path d="M2 12h2" />
      <path d="M20 12h2" />
      <path d="m6.34 17.66-1.41 1.41" />
      <path d="m19.07 4.93-1.41 1.41" />
    </svg>
  );
}

// Moon icon component
function MoonIcon({ className, size = 16 }: ThemeIconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
    </svg>
  );
}

// Monitor icon component for system theme
function MonitorIcon({ className, size = 16 }: ThemeIconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <rect width="20" height="14" x="2" y="3" rx="2" />
      <line x1="8" x2="16" y1="21" y2="21" />
      <line x1="12" x2="12" y1="17" y2="21" />
    </svg>
  );
}

/**
 * Get the effective theme based on system preference
 */
function getSystemTheme(): 'light' | 'dark' {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return 'light';
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

/**
 * Safely read from localStorage without throwing in sandboxed iframes or strict privacy modes.
 */
function safeStorageGet(key: string): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

/**
 * Safely write to localStorage without throwing in sandboxed iframes or strict privacy modes.
 */
function safeStorageSet(key: string, value: string): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Storage unavailable (sandboxed iframe, private browsing, quota exceeded)
  }
}

/**
 * Apply theme to the document
 */
function applyTheme(theme: Theme) {
  if (typeof document === 'undefined') return;
  
  const effectiveTheme = theme === 'system' ? getSystemTheme() : theme;
  const root = document.documentElement;
  
  root.classList.remove('light', 'dark');
  root.classList.add(effectiveTheme);
}

export function ThemeSwitcher({
  defaultTheme = 'system',
  storageKey = 'refast-theme',
  showSystemOption = true,
  mode = 'toggle',
  onChange,
  variant = 'ghost',
  size = 'md',
  className,
  ...props
}: ThemeSwitcherProps) {
  const [theme, setThemeState] = React.useState<Theme>(() => {
    const stored = safeStorageGet(storageKey) as Theme | null;
    if (stored && ['light', 'dark', 'system'].includes(stored)) {
      return stored;
    }
    return defaultTheme;
  });
  
  const [mounted, setMounted] = React.useState(false);
  const [isOpen, setIsOpen] = React.useState(false);
  const [dropdownSide, setDropdownSide] = React.useState<DropdownSide>('bottom');
  const containerRef = React.useRef<HTMLDivElement>(null);
  const triggerRef = React.useRef<HTMLButtonElement>(null);
  const menuRef = React.useRef<HTMLDivElement>(null);

  // Apply theme on mount and when theme changes
  React.useEffect(() => {
    setMounted(true);
    applyTheme(theme);
  }, [theme]);

  // Listen for system theme changes
  React.useEffect(() => {
    if (theme !== 'system' || typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;

    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
    const handleChange = () => applyTheme('system');

    mediaQuery.addEventListener('change', handleChange);
    return () => mediaQuery.removeEventListener('change', handleChange);
  }, [theme]);

  React.useEffect(() => {
    if (!isOpen || mode !== 'dropdown') return;

    const updateDropdownSide = () => {
      setDropdownSide(resolveDropdownSide(containerRef.current, 220));
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setIsOpen(false);
        triggerRef.current?.focus();
        return;
      }

      if (!menuRef.current) return;
      const items = Array.from(
        menuRef.current.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')
      );
      if (items.length === 0) return;

      const activeIdx = items.indexOf(document.activeElement as HTMLButtonElement);
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        const nextIdx = activeIdx < 0 ? 0 : (activeIdx + 1) % items.length;
        items[nextIdx]?.focus();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        const prevIdx = activeIdx <= 0 ? items.length - 1 : activeIdx - 1;
        items[prevIdx]?.focus();
      } else if (e.key === 'Home') {
        e.preventDefault();
        items[0]?.focus();
      } else if (e.key === 'End') {
        e.preventDefault();
        items[items.length - 1]?.focus();
      }
    };

    updateDropdownSide();
    window.addEventListener('resize', updateDropdownSide);
    window.addEventListener('scroll', updateDropdownSide, true);
    document.addEventListener('keydown', handleKeyDown);

    return () => {
      window.removeEventListener('resize', updateDropdownSide);
      window.removeEventListener('scroll', updateDropdownSide, true);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, mode]);

  const setTheme = React.useCallback((newTheme: Theme) => {
    setThemeState(newTheme);
    safeStorageSet(storageKey, newTheme);
    onChange?.(newTheme);
  }, [storageKey, onChange]);

  // Toggle between light and dark (for toggle mode)
  const toggleTheme = React.useCallback(() => {
    const currentEffective = theme === 'system' ? getSystemTheme() : theme;
    const newTheme = currentEffective === 'light' ? 'dark' : 'light';
    setTheme(newTheme);
  }, [theme, setTheme]);

  // Get current effective theme for display
  const effectiveTheme = theme === 'system' ? getSystemTheme() : theme;

  const variantClasses: Record<string, string> = {
    default: 'bg-primary text-primary-foreground hover:bg-primary/90',
    secondary: 'bg-secondary text-secondary-foreground hover:bg-secondary/80',
    destructive: 'bg-destructive text-destructive-foreground hover:bg-destructive/90',
    outline: 'border border-input bg-background hover:bg-accent hover:text-accent-foreground',
    ghost: 'hover:bg-accent hover:text-accent-foreground',
  };

  const buttonSizeClasses: Record<string, string> = {
    xs: 'h-7 w-7',
    sm: 'h-9 w-9',
    md: 'h-10 w-10',
    lg: 'h-11 w-11',
    xl: 'h-12 w-12',
  };

  const iconSize = getIconSize(size, 16);

  // Prevent hydration mismatch
  if (!mounted) {
    return (
      <button
        className={cn(
          'inline-flex items-center justify-center rounded-md font-medium transition-colors',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
          'disabled:pointer-events-none disabled:opacity-50',
          variantClasses[variant],
          buttonSizeClasses[size],
          className
        )}
        disabled
        {...props}
      >
        <span style={{ width: iconSize, height: iconSize }} className="shrink-0" />
      </button>
    );
  }

  if (mode === 'toggle') {
    return (
      <button
        type="button"
        onClick={toggleTheme}
        className={cn(
          'inline-flex items-center justify-center rounded-md font-medium transition-colors',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
          'disabled:pointer-events-none disabled:opacity-50',
          variantClasses[variant],
          buttonSizeClasses[size],
          className
        )}
        aria-label={`Switch to ${effectiveTheme === 'light' ? 'dark' : 'light'} theme`}
        {...props}
      >
        {effectiveTheme === 'light' ? (
          <SunIcon size={iconSize} className="shrink-0" />
        ) : (
          <MoonIcon size={iconSize} className="shrink-0" />
        )}
      </button>
    );
  }

  // Dropdown mode
  return (
    <div className={cn('relative', className)} {...props} ref={containerRef}>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className={cn(
          'inline-flex items-center justify-center rounded-md font-medium transition-colors',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
          'disabled:pointer-events-none disabled:opacity-50',
          variantClasses[variant],
          buttonSizeClasses[size]
        )}
        aria-label="Select theme"
        aria-expanded={isOpen}
        aria-haspopup="menu"
      >
        {effectiveTheme === 'light' ? (
          <SunIcon size={iconSize} className="shrink-0" />
        ) : (
          <MoonIcon size={iconSize} className="shrink-0" />
        )}
      </button>
      
      {isOpen && (
        <>
          {/* Backdrop to close on click outside */}
          <div
            className="fixed inset-0 z-40"
            onClick={() => setIsOpen(false)}
          />
          
          <div
            ref={menuRef}
            className={cn(
              'absolute right-0 z-50 min-w-[8rem]',
              'rounded-md border bg-popover p-1 text-popover-foreground shadow-md',
              'animate-in fade-in-0 zoom-in-95',
              dropdownSide === 'top' ? 'bottom-full mb-2' : 'top-full mt-2'
            )}
            role="menu"
          >
            <button
              type="button"
              onClick={() => {
                setTheme('light');
                setIsOpen(false);
              }}
              className={cn(
                'relative flex w-full cursor-default select-none items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none',
                'hover:bg-accent hover:text-accent-foreground',
                theme === 'light' && 'bg-accent'
              )}
              role="menuitem"
            >
              <SunIcon size={16} className="shrink-0" />
              Light
            </button>
            
            <button
              type="button"
              onClick={() => {
                setTheme('dark');
                setIsOpen(false);
              }}
              className={cn(
                'relative flex w-full cursor-default select-none items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none',
                'hover:bg-accent hover:text-accent-foreground',
                theme === 'dark' && 'bg-accent'
              )}
              role="menuitem"
            >
              <MoonIcon size={16} className="shrink-0" />
              Dark
            </button>
            
            {showSystemOption && (
              <button
                type="button"
                onClick={() => {
                  setTheme('system');
                  setIsOpen(false);
                }}
                className={cn(
                  'relative flex w-full cursor-default select-none items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none',
                  'hover:bg-accent hover:text-accent-foreground',
                  theme === 'system' && 'bg-accent'
                )}
                role="menuitem"
              >
                <MonitorIcon size={16} className="shrink-0" />
                System
              </button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

// ============================================================================
// Iframe
// ============================================================================

/**
 * Validate an Iframe `src` URL.
 * Allows only `http:`, `https:`, or relative `/` paths (rejecting `//`, `/\`,
 * `javascript:`, `vbscript:`, `data:`, `blob:`, etc.).
 */
export function sanitizeIframeSrc(src?: string): string | undefined {
  if (typeof src !== 'string') return undefined;
  // eslint-disable-next-line no-control-regex
  const cleaned = src.replace(/[\u0000-\u001F\u007F]+/g, '').trim();
  if (!cleaned) return undefined;

  // Reject protocol-relative // and backslash-prefixed /\ tricks
  if (/^\/[\\/]/.test(cleaned)) {
    return undefined;
  }

  // Allow relative paths starting with a single /
  if (cleaned.startsWith('/')) {
    return cleaned;
  }

  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return cleaned;
    }
  } catch {
    return undefined;
  }
  return undefined;
}

export interface IframeProps extends BaseProps {
  src?: string;
  srcdoc?: string;
  title?: string;
  name?: string;
  allow?: string;
  sandbox?: string;
  /** Explicit opt-in required to render `srcdoc` when sandbox is empty/disabled or combines `allow-scripts` with `allow-same-origin`. */
  allowUnsafeSrcdoc?: boolean;
  referrerPolicy?: React.HTMLAttributeReferrerPolicy;
  loading?: 'lazy' | 'eager';
  width?: string | number;
  height?: string | number;
  'data-refast-id'?: string;
}

export function Iframe({
  id,
  className,
  src,
  srcdoc,
  title,
  name,
  allow,
  sandbox,
  allowUnsafeSrcdoc = false,
  referrerPolicy,
  loading = 'lazy',
  width,
  height,
  style,
  'data-refast-id': dataRefastId,
  ...props
}: IframeProps) {
  const iframeStyle = {
    width: typeof width === 'number' ? `${width}px` : width,
    height: typeof height === 'number' ? `${height}px` : height,
    ...style,
  };

  // Default to a restrictive sandbox (`allow-scripts` only, opaque origin) when omitted.
  const effectiveSandbox =
    sandbox === undefined || sandbox === null ? 'allow-scripts' : sandbox;

  const safeSrc = sanitizeIframeSrc(src);

  // Disallow `srcdoc` when sandbox is empty/disabled or combines allow-scripts + allow-same-origin
  // unless explicitly opted in.
  const sandboxTokens = new Set(
    effectiveSandbox.trim().toLowerCase().split(/\s+/).filter(Boolean)
  );
  const isSandboxEmpty = effectiveSandbox.trim() === '';
  const combinesScriptsAndSameOrigin =
    sandboxTokens.has('allow-scripts') && sandboxTokens.has('allow-same-origin');

  let safeSrcdoc: string | undefined = srcdoc;
  if (srcdoc !== undefined && !allowUnsafeSrcdoc && (isSandboxEmpty || combinesScriptsAndSameOrigin)) {
    console.warn(
      '[Refast] Blocked Iframe srcdoc because sandbox is empty or combines allow-scripts with allow-same-origin. Pass allowUnsafeSrcdoc to explicitly opt in.'
    );
    safeSrcdoc = undefined;
  }

  return (
    <iframe
      id={id}
      className={cn('border-0', className)}
      src={safeSrc}
      srcDoc={safeSrcdoc}
      title={title}
      name={name}
      allow={allow}
      sandbox={effectiveSandbox}
      referrerPolicy={referrerPolicy}
      loading={loading}
      style={iframeStyle}
      data-refast-id={dataRefastId}
      {...props}
    />
  );
}

// ============================================================================
import { Toaster } from './toaster';
export { Toaster, type ToasterProps } from './toaster';



// ============================================================================
// Export all
// ============================================================================

export const UtilityComponents = {
  Separator,
  AspectRatio,
  ScrollArea,
  Collapsible,
  CollapsibleTrigger,
  CollapsibleContent,
  Carousel,
  CarouselContent,
  CarouselItem,
  CarouselPrevious,
  CarouselNext,
  ResizablePanelGroup,
  ResizablePanel,
  ResizableHandle,
  InputOTP,
  InputOTPGroup,
  InputOTPSlot,
  InputOTPSeparator,
  ThemeSwitcher,
  Toaster,
  Iframe,
};

