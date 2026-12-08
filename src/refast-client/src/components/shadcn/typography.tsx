import React, { type JSX } from 'react';
import { ExternalLink } from 'lucide-react';
import { cn, sanitizeUrl } from '../../utils';
import { Icon } from './icon';

/**
 * Validate a CSS color value to prevent CSS/style injection (no `;`, `{`, `}`, `url(`, etc.).
 */
export function isSafeCssColor(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 128) return false;

  // Reject characters or functions that can break out of CSS property values or load external resources
  if (/[;{}\\'"<>]/.test(trimmed)) return false;
  if (/(?:url|expression|import|javascript)\s*\(/i.test(trimmed)) return false;
  if (/@import/i.test(trimmed)) return false;
  if (!/^[a-zA-Z0-9#(),.%\s/_+-]+$/.test(trimmed)) return false;

  // Verify balanced parentheses
  let depth = 0;
  for (let i = 0; i < trimmed.length; i++) {
    const ch = trimmed[i];
    if (ch === '(') depth++;
    else if (ch === ')') {
      depth--;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

interface HeadingProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  level?: 1 | 2 | 3 | 4 | 5 | 6;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

/**
 * Heading component - typography heading.
 */
export function Heading({
  id,
  className,
  level = 1,
  children,
  style,
  'data-refast-id': dataRefastId,
}: HeadingProps): React.ReactElement<any> {
  const sizeClasses: Record<1 | 2 | 3 | 4 | 5 | 6, string> = {
    1: 'scroll-m-20 text-4xl font-bold tracking-tight',
    2: 'scroll-m-20 text-3xl font-semibold tracking-tight',
    3: 'scroll-m-20 text-2xl font-semibold tracking-tight',
    4: 'scroll-m-20 text-xl font-semibold tracking-tight',
    5: 'scroll-m-20 text-lg font-semibold tracking-tight',
    6: 'scroll-m-20 text-base font-semibold tracking-tight',
  };

  const rawLevel =
    typeof level === 'number' && Number.isFinite(level) ? Math.round(level) : 1;
  const safeLevel = Math.min(Math.max(rawLevel, 1), 6) as 1 | 2 | 3 | 4 | 5 | 6;

  const Tag = `h${safeLevel}` as keyof JSX.IntrinsicElements;

  return (
    <Tag
      id={id}
      className={cn(sizeClasses[safeLevel], className)}
      style={style}
      data-refast-id={dataRefastId}
    >
      {children}
    </Tag>
  );
}

interface ParagraphProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  lead?: boolean;
  muted?: boolean;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

/**
 * Paragraph component - typography paragraph.
 */
export function Paragraph({
  id,
  className,
  lead = false,
  muted = false,
  children,
  style,
  'data-refast-id': dataRefastId,
}: ParagraphProps): React.ReactElement<any> {
  return (
    <p
      id={id}
      className={cn(
        'leading-7',
        lead && 'text-xl text-muted-foreground',
        muted && 'text-sm text-muted-foreground',
        !lead && !muted && '[&:not(:first-child)]:mt-6',
        className
      )}
      style={style}
      data-refast-id={dataRefastId}
    >
      {children}
    </p>
  );
}

interface LinkProps {
  id?: string;
  className?: string;
  href?: string;
  variant?: 'default' | 'unstyled';
  target?: '_blank' | '_self' | '_parent' | '_top';
  external?: boolean;
  onClick?: () => void;
  children?: React.ReactNode;
  style?: React.CSSProperties;
  'data-refast-id'?: string;
}

/**
 * Link component - typography link.
 */
export function Link({
  id,
  className,
  href = '#',
  variant = 'default',
  target = '_self',
  external = false,
  onClick,
  children,
  style,
  'data-refast-id': dataRefastId,
}: LinkProps): React.ReactElement<any> {
  const safeHref = sanitizeUrl(href, { allowMailto: true, allowTel: true, fallback: '#' });
  const resolvedTarget = external ? '_blank' : target;
  const resolvedRel =
    external || resolvedTarget === '_blank' ? 'noopener noreferrer' : undefined;

  return (
    <a
      id={id}
      href={safeHref}
      target={resolvedTarget}
      rel={resolvedRel}
      onClick={onClick}
      className={cn(
        variant === 'default' && 'font-medium text-primary px-2 hover:bg-accent',
        className
      )}
      style={style}
      data-refast-id={dataRefastId}
    >
      {children}
      {external && variant === 'default' && (
        <ExternalLink className="inline-block ml-1 align-middle" size={12} />
      )}
    </a>
  );
}

type BlockQuoteColor = 'default' | 'secondary' | 'destructive' | 'info' | 'success' | 'warning';

const NAMED_COLORS = new Set<string>(['default', 'secondary', 'destructive', 'info', 'success', 'warning']);

/** Tailwind classes for named color variants */
const namedColorClasses: Record<BlockQuoteColor, { border: string; bg: string; iconColor: string }> = {
  default:     { border: 'border-border',       bg: 'bg-muted/50',            iconColor: 'text-foreground' },
  secondary:   { border: 'border-secondary',    bg: 'bg-secondary/20',        iconColor: 'text-secondary-foreground' },
  destructive: { border: 'border-destructive',  bg: 'bg-destructive/10',      iconColor: 'text-destructive' },
  info:        { border: 'border-info',         bg: 'bg-info/10',             iconColor: 'text-info' },
  success:     { border: 'border-success',      bg: 'bg-success/10',          iconColor: 'text-success' },
  warning:     { border: 'border-warning',      bg: 'bg-warning/10',          iconColor: 'text-warning' },
};

interface BlockQuoteProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  /** Attribution / author displayed below the quote. */
  cite?: string;
  /** Color variant (named) or any CSS color value for background and border. */
  color?: string;
  /** Lucide icon name to display above the quote body. */
  icon?: string;
  /** Icon size in pixels. */
  iconSize?: number;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

/**
 * BlockQuote component - styled blockquote with optional icon, color, and attribution.
 */
export function BlockQuote({
  id,
  className,
  style,
  cite,
  color = 'default',
  icon,
  iconSize = 20,
  children,
  'data-refast-id': dataRefastId,
}: BlockQuoteProps): React.ReactElement<any> {
  const isNamed = NAMED_COLORS.has(color);
  const safeCustomColor = !isNamed && isSafeCssColor(color) ? color.trim() : null;
  const namedClasses = isNamed
    ? namedColorClasses[color as BlockQuoteColor]
    : !safeCustomColor
      ? namedColorClasses.default
      : null;

  // For validated custom CSS colors build inline styles
  const genericStyle: React.CSSProperties = safeCustomColor
    ? {
        borderColor: safeCustomColor,
        backgroundColor: `color-mix(in srgb, ${safeCustomColor} 12%, transparent)`,
      }
    : {};

  return (
    <blockquote
      id={id}
      className={cn(
        'border-l-4 rounded-md p-4 my-4 space-y-2',
        namedClasses ? `${namedClasses.border} ${namedClasses.bg}` : '',
        className
      )}
      style={{ ...genericStyle, ...style }}
      data-refast-id={dataRefastId}
    >
      {icon && (
        <div
          className={cn(
            'mb-1',
            namedClasses ? namedClasses.iconColor : ''
          )}
          style={safeCustomColor ? { color: safeCustomColor } : undefined}
        >
          <Icon name={icon} size={iconSize} />
        </div>
      )}
      <p className="italic text-foreground leading-relaxed">
        {children}
      </p>
      {cite && (
        <footer className="text-sm text-muted-foreground">
          &mdash;&nbsp;{cite}
        </footer>
      )}
    </blockquote>
  );
}

interface ListProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  ordered?: boolean;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

/**
 * List component - typography list.
 */
export function List({
  id,
  className,
  style,
  ordered = false,
  children,
  'data-refast-id': dataRefastId,
}: ListProps): React.ReactElement<any> {
  const Tag = ordered ? 'ol' : 'ul';

  // Auto-wrap children that aren't already <li> elements
  const wrappedChildren = React.Children.map(children, (child) => {
    if (
      React.isValidElement(child) &&
      (child.type === 'li' ||
        (child as React.ReactElement<{ className?: string }>).props?.className?.includes('list-item'))
    ) {
      return child;
    }
    return <li>{child}</li>;
  });

  return (
    <Tag
      id={id}
      className={cn(
        'my-6 ml-6',
        ordered ? 'list-decimal' : 'list-disc',
        '[&>li]:mt-2',
        className
      )}
      style={style}
      data-refast-id={dataRefastId}
    >
      {wrappedChildren}
    </Tag>
  );
}

interface ListItemProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

/**
 * ListItem component - typography list item.
 */
export function ListItem({
  id,
  className,
  style,
  children,
  'data-refast-id': dataRefastId,
}: ListItemProps): React.ReactElement<any> {
  return (
    <li id={id} className={cn('', className)} data-refast-id={dataRefastId} style={style}>
      {children}
    </li>
  );
}

interface LabelProps {
  id?: string;
  className?: string;
  htmlFor?: string;
  required?: boolean;
  children?: React.ReactNode;
  style?: React.CSSProperties;
  'data-refast-id'?: string;
}

/**
 * Label component - typography label.
 */
export function Label({
  id,
  className,
  htmlFor,
  required = false,
  children,
  style,
  'data-refast-id': dataRefastId,
}: LabelProps): React.ReactElement<any> {
  return (
    <label
      id={id}
      htmlFor={htmlFor}
      className={cn(
        'text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70',
        className
      )}
      style={style}
      data-refast-id={dataRefastId}
    >
      {children}
      {required && <span className="ml-1 text-destructive">*</span>}
    </label>
  );
}

interface KbdProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

/**
 * Kbd component - renders a keyboard key in a styled <kbd> element.
 */
export function Kbd({
  id,
  className,
  style,
  children,
  'data-refast-id': dataRefastId,
}: KbdProps): React.ReactElement<any> {
  return (
    <kbd
      id={id}
      className={cn(
        'pointer-events-none inline-flex h-5 select-none items-center gap-1 rounded border border-border bg-muted px-1.5 font-mono text-[10px] font-medium text-muted-foreground',
        className
      )}
      style={style}
      data-refast-id={dataRefastId}
    >
      {children}
    </kbd>
  );
}
