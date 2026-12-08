import React, { type JSX } from 'react';
import { ExternalLink, Copy, Check, X } from 'lucide-react';
import { cn } from '../../utils';
import { Icon } from './icon';
import { Badge } from './feedback';
import { ComponentRenderer } from '../ComponentRenderer';
import { componentRegistry } from '../registry';
import { refastBus } from '../../utils/eventBus';

/**
 * Sanitize a URL for `href` attributes.
 * Blocks `javascript:`, `vbscript:`, `data:`, `blob:`, control characters,
 * and backslash protocol-relative bypasses (`/\evil.com`).
 */
export function sanitizeHref(url: string | undefined, fallback: string): string;
export function sanitizeHref(url: string | undefined, fallback?: undefined): string | undefined;
export function sanitizeHref(url: string | undefined, fallback?: string): string | undefined {
  if (typeof url !== 'string') return fallback;
  // eslint-disable-next-line no-control-regex
  const cleaned = url.replace(/[\u0000-\u001F\u007F]+/g, '').trim();
  if (!cleaned) return fallback;

  if (cleaned.startsWith('#') || cleaned.startsWith('?')) {
    return cleaned;
  }

  // Block backslash protocol-relative bypass (`/\evil.com`)
  if (/^\/\\/.test(cleaned)) {
    return fallback;
  }

  if (cleaned.startsWith('/') || cleaned.startsWith('./') || cleaned.startsWith('../')) {
    if (cleaned.startsWith('//')) {
      try {
        const base = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
        const parsed = new URL(cleaned, base);
        return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? cleaned : fallback;
      } catch {
        return fallback;
      }
    }
    return cleaned;
  }

  const schemeMatch = /^([a-zA-Z][a-zA-Z0-9+.-]*):/.exec(cleaned);
  if (schemeMatch) {
    const scheme = schemeMatch[1].toLowerCase();
    if (scheme === 'http' || scheme === 'https' || scheme === 'mailto' || scheme === 'tel') {
      return cleaned;
    }
    return fallback;
  }

  // Relative path without leading slash
  try {
    const base = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
    const parsed = new URL(cleaned, base);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return cleaned;
    }
  } catch {
    return fallback;
  }
  return fallback;
}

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

/**
 * Internal copy-to-clipboard button shown on hover over code blocks.
 */
function CopyButton({ text }: { text: string }): React.ReactElement<any> {
  const [status, setStatus] = React.useState<'idle' | 'copied' | 'error'>('idle');
  const timeoutRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  React.useEffect(() => {
    return () => {
      if (timeoutRef.current !== null) {
        clearTimeout(timeoutRef.current);
        timeoutRef.current = null;
      }
    };
  }, []);

  const scheduleReset = () => {
    if (timeoutRef.current !== null) {
      clearTimeout(timeoutRef.current);
    }
    timeoutRef.current = setTimeout(() => {
      setStatus('idle');
      timeoutRef.current = null;
    }, 2000);
  };

  const handleCopy = async () => {
    // navigator.clipboard requires a secure context (HTTPS / localhost).
    // Fall back to a selection-based copy for plain HTTP deployments.
    const copyViaSelection = (): boolean => {
      const el = document.createElement('textarea');
      el.value = text;
      el.setAttribute('readonly', '');
      el.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0';
      document.body.appendChild(el);
      el.select();
      // eslint-disable-next-line @typescript-eslint/no-deprecated
      const ok = document.execCommand('copy');
      document.body.removeChild(el);
      return ok;
    };

    try {
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(text);
      } else if (!copyViaSelection()) {
        throw new Error('copy failed');
      }
      setStatus('copied');
      scheduleReset();
    } catch {
      setStatus('error');
      scheduleReset();
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="absolute top-2 right-2 z-10 p-1.5 rounded-md bg-background/80 hover:bg-muted border border-border text-muted-foreground hover:text-foreground transition-all opacity-0 group-hover:opacity-100 focus:opacity-100"
      title={status === 'copied' ? 'Copied!' : status === 'error' ? 'Copy failed' : 'Copy code'}
      aria-label="Copy code to clipboard"
    >
      {status === 'copied' ? <Check size={14} /> : status === 'error' ? <X size={14} /> : <Copy size={14} />}
    </button>
  );
}

/**
 * Hook to detect current theme (light/dark) from document.documentElement.
 * Watches for class changes on the <html> element.
 */
function useTheme(): 'light' | 'dark' {
  const [theme, setTheme] = React.useState<'light' | 'dark'>(() => {
    if (typeof document !== 'undefined') {
      return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
    }
    return 'light';
  });

  React.useEffect(() => {
    if (typeof document === 'undefined') return;

    // Do an initial check in case the class was changed before the effect ran
    const isInitialDark = document.documentElement.classList.contains('dark');
    if ((isInitialDark && theme === 'light') || (!isInitialDark && theme === 'dark')) {
      setTheme(isInitialDark ? 'dark' : 'light');
    }

    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        if (mutation.type === 'attributes' && mutation.attributeName === 'class') {
          const isDark = document.documentElement.classList.contains('dark');
          setTheme(isDark ? 'dark' : 'light');
        }
      }
    });

    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['class'],
    });

    return () => observer.disconnect();
  }, []);

  return theme;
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
  const safeHref = sanitizeHref(href, '#');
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

// ── Syntax-highlighter singleton ──────────────────────────────────────────
// Loaded once at module level so the first Code block render can read the
// result synchronously (via useState initializer) if the promise already
// resolved. This eliminates the flash-of-unstyled-code on first page load.

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type _SHType = React.ComponentType<any>;
type _SHCache = {
  SyntaxHighlighter: _SHType;
  styles: { light: Record<string, React.CSSProperties>; dark: Record<string, React.CSSProperties> };
};

let _shCache: _SHCache | null = null;
let _shPromise: Promise<void> | null = null;
const _shListeners = new Set<() => void>();

function _loadSyntaxHighlighter(): Promise<void> {
  if (_shPromise) return _shPromise;
  _shPromise = (async () => {
    try {
      const [PrismLightModule, oneDarkModule, oneLightModule] = await Promise.all([
        import('react-syntax-highlighter/dist/esm/prism-light'),
        import('react-syntax-highlighter/dist/esm/styles/prism/one-dark'),
        import('react-syntax-highlighter/dist/esm/styles/prism/one-light'),
      ]);
      const PrismLight = PrismLightModule.default;
      const [javascript, typescript, python, bash, json, css, jsx, tsx, sql, yaml, markdown] = await Promise.all([
        import('react-syntax-highlighter/dist/esm/languages/prism/javascript'),
        import('react-syntax-highlighter/dist/esm/languages/prism/typescript'),
        import('react-syntax-highlighter/dist/esm/languages/prism/python'),
        import('react-syntax-highlighter/dist/esm/languages/prism/bash'),
        import('react-syntax-highlighter/dist/esm/languages/prism/json'),
        import('react-syntax-highlighter/dist/esm/languages/prism/css'),
        import('react-syntax-highlighter/dist/esm/languages/prism/jsx'),
        import('react-syntax-highlighter/dist/esm/languages/prism/tsx'),
        import('react-syntax-highlighter/dist/esm/languages/prism/sql'),
        import('react-syntax-highlighter/dist/esm/languages/prism/yaml'),
        import('react-syntax-highlighter/dist/esm/languages/prism/markdown'),
      ]);
      PrismLight.registerLanguage('javascript', javascript.default);
      PrismLight.registerLanguage('js', javascript.default);
      PrismLight.registerLanguage('typescript', typescript.default);
      PrismLight.registerLanguage('ts', typescript.default);
      PrismLight.registerLanguage('python', python.default);
      PrismLight.registerLanguage('py', python.default);
      PrismLight.registerLanguage('bash', bash.default);
      PrismLight.registerLanguage('shell', bash.default);
      PrismLight.registerLanguage('sh', bash.default);
      PrismLight.registerLanguage('json', json.default);
      PrismLight.registerLanguage('css', css.default);
      PrismLight.registerLanguage('jsx', jsx.default);
      PrismLight.registerLanguage('tsx', tsx.default);
      PrismLight.registerLanguage('sql', sql.default);
      PrismLight.registerLanguage('yaml', yaml.default);
      PrismLight.registerLanguage('yml', yaml.default);
      PrismLight.registerLanguage('markdown', markdown.default);
      PrismLight.registerLanguage('md', markdown.default);
      _shCache = {
        SyntaxHighlighter: PrismLight,
        styles: {
          light: oneLightModule.default as Record<string, React.CSSProperties>,
          dark: oneDarkModule.default as Record<string, React.CSSProperties>,
        },
      };
      _shListeners.forEach((fn) => fn());
    } catch (error) {
      _shPromise = null;
      console.error('Failed to load syntax highlighter:', error);
    }
  })();
  return _shPromise;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type _MarkdownCache = {
  ReactMarkdown: React.ComponentType<any>;
  remarkGfm: any;
  rehypeRaw: any;
  rehypeSanitize: any;
  defaultSchema: any;
};

let _markdownCache: _MarkdownCache | null = null;
let _markdownPromise: Promise<void> | null = null;
const _markdownListeners = new Set<() => void>();

function _loadMarkdownLibraries(): Promise<void> {
  if (_markdownPromise) return _markdownPromise;
  _markdownPromise = (async () => {
    try {
      const [reactMarkdownModule, remarkGfmModule, rehypeRawModule, rehypeSanitizeModule] =
        await Promise.all([
          import('react-markdown'),
          import('remark-gfm'),
          import('rehype-raw'),
          import('rehype-sanitize'),
        ]);
      _markdownCache = {
        ReactMarkdown: reactMarkdownModule.default as React.ComponentType<any>,
        remarkGfm: remarkGfmModule.default,
        rehypeRaw: rehypeRawModule.default,
        rehypeSanitize: rehypeSanitizeModule.default,
        defaultSchema: rehypeSanitizeModule.defaultSchema,
      };
      _markdownListeners.forEach((fn) => fn());
    } catch (error) {
      _markdownPromise = null;
      console.error('Failed to load markdown libraries:', error);
    }
  })();
  return _markdownPromise;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type _LatexCache = {
  remarkMath: any;
  rehypeKatex: any;
};

let _latexCache: _LatexCache | null = null;
let _latexPromise: Promise<void> | null = null;
const _latexListeners = new Set<() => void>();

function _loadLatexLibraries(): Promise<void> {
  if (_latexPromise) return _latexPromise;
  _latexPromise = (async () => {
    try {
      const { remarkMath: rM, rehypeKatex: rHK } = await import('../../loaders/katex-loader');
      _latexCache = {
        remarkMath: rM,
        rehypeKatex: rHK,
      };
      _latexListeners.forEach((fn) => fn());
    } catch (error) {
      _latexPromise = null;
      console.error('Failed to load LaTeX plugins:', error);
    }
  })();
  return _latexPromise;
}

// ─────────────────────────────────────────────────────────────────────────────

interface CodeProps {
  id?: string;
  className?: string;
  inline?: boolean;
  showLineNumbers?: boolean;
  language?: string;
  code?: string;
  children?: React.ReactNode;
  style?: React.CSSProperties;
  'data-refast-id'?: string;
}

/**
 * Code component - typography code with syntax highlighting.
 * Automatically adapts to light/dark theme.
 */
export function Code({
  id,
  className,
  inline = true,
  showLineNumbers = false,
  language,
  code,
  children,
  style,
  'data-refast-id': dataRefastId,
}: CodeProps): React.ReactElement<any> {
  const theme = useTheme();

  // Read from the singleton cache synchronously so that components mounting
  // after the first load never see the plain-text fallback.
  const [highlighter, setHighlighter] = React.useState<_SHCache | null>(() => _shCache);

  // Extract code string from children (which might be React nodes or strings)
  const codeString = React.useMemo(() => {
    if (code) return code;

    const extractText = (node: React.ReactNode): string => {
      if (typeof node === 'string') return node;
      if (typeof node === 'number') return String(node);
      if (!node) return '';
      if (Array.isArray(node)) return node.map(extractText).join('');
      if (React.isValidElement(node)) {
        // Extract text from React element's children
        // In React 19, element.props is typed as unknown — cast to access children
        return extractText((node.props as { children?: React.ReactNode }).children);
      }
      return '';
    };
    return extractText(children);
  }, [children, code]);

  React.useEffect(() => {
    if (inline) return;
    // Already loaded — nothing to do.
    if (_shCache) {
      if (!highlighter) setHighlighter(_shCache);
      return;
    }
    // Subscribe so we re-render once the singleton resolves.
    const notify = () => setHighlighter(_shCache);
    _shListeners.add(notify);
    _loadSyntaxHighlighter();
    return () => { _shListeners.delete(notify); };
  }, [inline, highlighter]);

  // Get the current style based on theme
  const SyntaxHighlighter = highlighter?.SyntaxHighlighter ?? null;
  const currentStyle = highlighter ? highlighter.styles[theme] : null;

  if (inline) {
    return (
      <code
        id={id}
        className={cn(
          'relative rounded bg-muted px-[0.3rem] py-[0.2rem] font-mono text-sm font-semibold',
          className
        )}
        style={style}
        data-refast-id={dataRefastId}
        data-language={language}
      >
        {codeString}
      </code>
    );
  }

  // Use syntax highlighter if loaded
  if (SyntaxHighlighter && currentStyle) {
    return (
      <div
        id={id}
        className={cn('relative group mb-4 mt-6', className)}
        style={style}
        data-refast-id={dataRefastId}
        data-language={language}
      >
        <div className="overflow-auto">
          <SyntaxHighlighter
            language={language || 'text'}
            style={currentStyle}
            customStyle={{
              margin: 0,
              borderRadius: '0',
              fontSize: '0.875rem',
            }}
            showLineNumbers={showLineNumbers}
          >
            {codeString}
          </SyntaxHighlighter>
        </div>
        <CopyButton text={codeString} />
      </div>
    );
  }

  // Fallback to plain code block while loading
  return (
    <div
      id={id}
      className={cn('relative group mb-4 mt-6', className)}
      data-refast-id={dataRefastId}
      data-language={language}
      style={style}
    >
      <div className="overflow-auto">
        <pre
          className={cn(
            'py-4',
            theme === 'dark' ? 'bg-zinc-950 text-white' : 'bg-zinc-100 text-zinc-900',
          )}
        >
          <code className="relative bg-transparent px-4 py-[0.2rem] font-mono text-sm text-inherit">
            {codeString}
          </code>
        </pre>
      </div>
      <CopyButton text={codeString} />
    </div>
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
    if (React.isValidElement(child) && (child.type === 'li' || (child as React.ReactElement<{ className?: string }>).props?.className?.includes('list-item'))) {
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

/**
 * Internal component that lazy-loads Mermaid and renders a diagram.
 */
interface MermaidDiagramProps {
  code: string;
  theme: 'light' | 'dark';
}

export function MermaidDiagram({ code, theme }: MermaidDiagramProps) {
  const [svg, setSvg] = React.useState<string>('');
  const [error, setError] = React.useState<string>('');
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    let cancelled = false;
    setError('');
    setLoading(true);

    const renderDiagram = async () => {
      try {
        const [mermaidModule, dompurifyModule] = await Promise.all([
          import('mermaid'),
          import('dompurify'),
        ]);
        const mermaidLib = mermaidModule.default;
        const DOMPurify = dompurifyModule.default;

        mermaidLib.initialize({
          startOnLoad: false,
          securityLevel: 'strict',
          theme: theme === 'dark' ? 'dark' : 'default',
        });

        const uniqueId = `mermaid-${Math.random().toString(36).slice(2)}`;
        const { svg: renderedSvg } = await mermaidLib.render(uniqueId, code);
        const sanitizedSvg = DOMPurify.sanitize(renderedSvg, {
          USE_PROFILES: { svg: true, svgFilters: true },
        });

        if (!cancelled) {
          setSvg(sanitizedSvg);
          setError('');
          setLoading(false);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to render diagram');
          setLoading(false);
        }
      }
    };

    renderDiagram();
    return () => { cancelled = true; };
  // Re-render only when code or theme actually changes
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code, theme]);

  if (loading) {
    return (
      <div className="flex items-center justify-center p-8 text-muted-foreground text-sm">
        Loading diagram…
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded border border-destructive p-4 text-destructive text-sm font-mono whitespace-pre-wrap">
        {error}
      </div>
    );
  }

  return (
    <div
      className="flex justify-center overflow-auto py-4"
      // Sanitized with DOMPurify SVG profile + Mermaid securityLevel: 'strict'
      // eslint-disable-next-line react/no-danger
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}

/**
 * Components that must NEVER be instantiated from raw Markdown markup
 * (even if registered in componentRegistry or passed via `allowedComponents`).
 */
export const DANGEROUS_MARKDOWN_COMPONENTS = new Set<string>([
  'iframe',
  'form',
  'timer',
  'keyboardshortcut',
  'fileuploader',
  'connectionstatus',
  'charttooltip',
  'chartlegend',
  'script',
  'style',
  'object',
  'embed',
  'base',
  'meta',
  'link',
  'markdown',
  'mermaid',
]);

/**
 * HTML tags that must always be stripped (including their contents) by rehype-sanitize.
 */
const ALWAYS_STRIPPED_TAGS = [
  'script',
  'style',
  'iframe',
  'object',
  'embed',
  'form',
  'base',
  'meta',
  'link',
  'template',
  'svg',
  'math',
  'noscript',
];

const ALWAYS_STRIPPED_TAG_SET = new Set<string>(ALWAYS_STRIPPED_TAGS);

/**
 * Minimal safe Markdown-generated HAST tags permitted when `allowHtml === false`
 * (excludes raw HTML tags such as `details`, `summary`, `svg`, `script`, `iframe`, `style`, etc.).
 */
const SAFE_MARKDOWN_ONLY_TAGS = [
  'p',
  'br',
  'hr',
  'h1',
  'h2',
  'h3',
  'h4',
  'h5',
  'h6',
  'strong',
  'em',
  'del',
  's',
  'ul',
  'ol',
  'li',
  'blockquote',
  'pre',
  'code',
  'a',
  'img',
  'table',
  'thead',
  'tbody',
  'tfoot',
  'tr',
  'th',
  'td',
  'input',
  'span',
  'div',
  'sup',
  'sub',
  'section',
];

/**
 * Safe attributes permitted on custom Refast components embedded in Markdown.
 */
const SAFE_CUSTOM_COMPONENT_ATTRS = [
  'className',
  'variant',
  'size',
  'title',
  'description',
  'label',
  'value',
  'placeholder',
  'disabled',
  'icon',
  'color',
  'align',
  'orientation',
  'level',
  'ordered',
  'inline',
  'language',
  'code',
  'cite',
  'type',
  'status',
  'href',
  'target',
  'external',
  'width',
  'height',
  'ratio',
  'columns',
  'gap',
  'padding',
  'open',
  'defaultOpen',
  'defaultValue',
  'alt',
  'src',
  'dataBuilding',
  'data-building',
  'data*',
];

const FORBIDDEN_COMPONENT_PROP_NAMES = new Set<string>([
  'formatter',
  'tickformatter',
  'tick_formatter',
  'labelformatter',
  'label_formatter',
  'srcdoc',
  'src_doc',
  'dangerouslysetinnerhtml',
  'dangerously_set_inner_html',
  'jsfunction',
  'js_function',
  'boundmethod',
  'bound_method',
  '__proto__',
  'constructor',
  'prototype',
  'node',
]);

/**
 * Strip dangerous props before passing Markdown-derived attributes into `<ComponentRenderer>`.
 */
export function sanitizeMarkdownComponentProps(
  props: Record<string, unknown>
): Record<string, unknown> {
  const safe: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(props)) {
    const lowerKey = key.toLowerCase();
    // Block all event handler props (onclick, onClick, onerror, on_click, etc.)
    if (lowerKey.startsWith('on')) continue;
    // Block explicitly dangerous / code-execution / prototype props
    if (FORBIDDEN_COMPONENT_PROP_NAMES.has(lowerKey)) continue;
    // Block forged Refast action/callback/jsFunction objects
    if (value && typeof value === 'object') {
      const obj = value as Record<string, unknown>;
      if (
        'jsFunction' in obj ||
        'js_function' in obj ||
        'boundMethod' in obj ||
        'bound_method' in obj ||
        'callbackId' in obj ||
        'callback_id' in obj ||
        'actionType' in obj
      ) {
        continue;
      }
    }
    if (lowerKey === 'href' && typeof value === 'string') {
      safe[key] = sanitizeHref(value, '#');
      continue;
    }
    if (lowerKey === 'src' && typeof value === 'string') {
      const safeSrc = sanitizeHref(value, undefined);
      if (safeSrc) safe[key] = safeSrc;
      continue;
    }
    safe[key] = value;
  }
  return safe;
}

/**
 * Build a strict `rehype-sanitize` schema based on `defaultSchema`.
 * Always strips `<script>`, `<style>`, `<iframe>`, `<object>`, `<embed>`, `<form>`,
 * `<base>`, `<meta>`, `<link>`, `<svg>`, all `on*` attributes, and unsafe URL protocols.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function buildMarkdownSanitizeSchema(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  baseSchema: any,
  allowHtml: boolean,
  allowedCustomTagNames: string[]
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
): any {
  const safeCustomLower = Array.from(
    new Set(
      [...allowedCustomTagNames, 'custom-component']
        .map((name) => name.toLowerCase())
        .filter((name) => !DANGEROUS_MARKDOWN_COMPONENTS.has(name) && !ALWAYS_STRIPPED_TAG_SET.has(name))
    )
  );

  const baseTags: string[] = allowHtml
    ? ((baseSchema?.tagNames as string[] | undefined) ?? SAFE_MARKDOWN_ONLY_TAGS).filter(
        (tag) => !ALWAYS_STRIPPED_TAG_SET.has(tag.toLowerCase())
      )
    : SAFE_MARKDOWN_ONLY_TAGS;

  const tagNames = Array.from(new Set([...baseTags, ...safeCustomLower]));

  // Clone attributes and remove form-action attributes from global '*'
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const baseAttributes: Record<string, any[]> = { ...(baseSchema?.attributes ?? {}) };
  if (Array.isArray(baseAttributes['*'])) {
    const blockedGlobalAttrs = new Set(['action', 'method', 'enctype', 'formaction', 'style']);
    baseAttributes['*'] = baseAttributes['*'].filter((attr) => {
      const attrName = Array.isArray(attr) ? String(attr[0]) : String(attr);
      const lower = attrName.toLowerCase();
      return !lower.startsWith('on') && !blockedGlobalAttrs.has(lower);
    });
  }

  for (const tag of safeCustomLower) {
    // Keep GFM checkbox restrictions intact for 'input'
    if (tag === 'input') continue;
    const existing = Array.isArray(baseAttributes[tag]) ? baseAttributes[tag] : [];
    baseAttributes[tag] = Array.from(new Set([...existing, ...SAFE_CUSTOM_COMPONENT_ATTRS]));
  }

  return {
    ...baseSchema,
    strip: ALWAYS_STRIPPED_TAGS,
    tagNames,
    attributes: baseAttributes,
    protocols: {
      cite: ['http', 'https'],
      href: ['http', 'https', 'mailto'],
      longDesc: ['http', 'https'],
      src: ['http', 'https'],
    },
  };
}

// Cache stable component wrappers per Refast component name so theme changes
// or lazy chunk loads never unmount/remount embedded custom components.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const _customTagWrapperCache = new Map<string, React.ComponentType<any>>();

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function getCustomTagWrapper(name: string): React.ComponentType<any> {
  let wrapper = _customTagWrapperCache.get(name);
  if (!wrapper) {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    wrapper = function MarkdownCustomComponent({ children, ...props }: Record<string, any>) {
      const isBuilding = props['data-building'] === 'true' || props['dataBuilding'] === 'true';
      if (isBuilding) {
        return <ComponentBuildingIndicator name={name}>{children}</ComponentBuildingIndicator>;
      }

      const safeProps = sanitizeMarkdownComponentProps(props);
      const tree = {
        type: name,
        props: safeProps,
        children: React.Children.toArray(children),
      };

      return <ComponentRenderer tree={tree as any} />;
    };
    wrapper.displayName = `MarkdownCustom(${name})`;
    _customTagWrapperCache.set(name, wrapper);
  }
  return wrapper;
}

const KATEX_SAFE_OPTIONS = {
  trust: false,
  maxSize: 20,
  maxExpand: 200,
  strict: false,
};

interface MarkdownProps {
  id?: string;
  className?: string;
  style?: React.CSSProperties;
  content: string;
  allowHtml?: boolean;
  /** Optional explicit allowlist of Refast component names permitted inside Markdown. */
  allowedComponents?: string[];
  /** Enable Mermaid diagram rendering in fenced ```mermaid blocks. Loaded on demand. */
  enableMermaid?: boolean;
  /** Enable LaTeX / KaTeX math rendering ($…$ and $$…$$). Loaded on demand. */
  enableLatex?: boolean;
  customComponents?: Record<string, any>;
  'data-refast-id'?: string;
}

/**
 * Markdown component - renders Markdown content.
 * Uses react-markdown with remark-gfm for GitHub Flavored Markdown.
 * Automatically adapts code block styling to light/dark theme.
 */
export function Markdown({
  id,
  className,
  style,
  content,
  allowHtml = false,
  allowedComponents,
  enableMermaid = false,
  enableLatex = false,
  customComponents,
  'data-refast-id': dataRefastId,
}: MarkdownProps): React.ReactElement<any> {
  const theme = useTheme();

  const [mdCache, setMdCache] = React.useState<_MarkdownCache | null>(() => _markdownCache);
  const [highlighter, setHighlighter] = React.useState<_SHCache | null>(() => _shCache);
  const [latexCache, setLatexCache] = React.useState<_LatexCache | null>(() => _latexCache);

  React.useEffect(() => {
    if (_markdownCache) {
      if (!mdCache) setMdCache(_markdownCache);
      return;
    }
    const notify = () => setMdCache(_markdownCache);
    _markdownListeners.add(notify);
    _loadMarkdownLibraries();
    return () => { _markdownListeners.delete(notify); };
  }, [mdCache]);

  const hasFencedCode = React.useMemo(
    () => typeof content === 'string' && /(?:^|\n) {0,3}(?:```|~~~)/.test(content),
    [content]
  );

  React.useEffect(() => {
    if (!hasFencedCode) return;
    if (_shCache) {
      if (!highlighter) setHighlighter(_shCache);
      return;
    }
    const notify = () => setHighlighter(_shCache);
    _shListeners.add(notify);
    _loadSyntaxHighlighter();
    return () => { _shListeners.delete(notify); };
  }, [hasFencedCode, highlighter]);

  React.useEffect(() => {
    if (!enableLatex) return;
    if (_latexCache) {
      if (!latexCache) setLatexCache(_latexCache);
      return;
    }
    const notify = () => setLatexCache(_latexCache);
    _latexListeners.add(notify);
    _loadLatexLibraries();
    return () => { _latexListeners.delete(notify); };
  }, [enableLatex, latexCache]);

  const ReactMarkdown = mdCache?.ReactMarkdown || null;
  const remarkGfm = mdCache?.remarkGfm || null;
  const rehypeRaw = mdCache?.rehypeRaw || null;
  const rehypeSanitize = mdCache?.rehypeSanitize || null;
  const defaultSchema = mdCache?.defaultSchema || null;
  const SyntaxHighlighter = highlighter?.SyntaxHighlighter || null;
  const highlightStyles = highlighter?.styles || null;
  const remarkMath = latexCache?.remarkMath || null;
  const rehypeKatex = latexCache?.rehypeKatex || null;

  const [extensionEpoch, setExtensionEpoch] = React.useState<number>(0);
  React.useEffect(() => {
    return refastBus.on('refast:extension-loaded', () => setExtensionEpoch((v) => v + 1));
  }, []);

  // Compute safe custom Refast component names permitted in this Markdown instance
  const allowedCustomComponentNames = React.useMemo(() => {
    const registryNames = componentRegistry
      .list()
      .filter((name) => !DANGEROUS_MARKDOWN_COMPONENTS.has(name.toLowerCase()));

    if (allowedComponents !== undefined) {
      const explicitSet = new Set(
        allowedComponents
          .filter((name): name is string => typeof name === 'string' && name.length > 0)
          .map((name) => name.toLowerCase())
          .filter((lower) => !DANGEROUS_MARKDOWN_COMPONENTS.has(lower))
      );
      return registryNames.filter((name) => explicitSet.has(name.toLowerCase()));
    }

    return registryNames;
  }, [allowedComponents, extensionEpoch]);

  const processedContent = React.useMemo(() => {
    return markOpenComponents(content, allowedCustomComponentNames);
  }, [content, allowedCustomComponentNames]);

  // Only detect safe PascalCase custom Refast tags outside code blocks/spans
  // (never case-insensitive, so raw lowercase HTML like `<input>` or `<svg>` never enables rehypeRaw)
  const hasSafeCustomTags = React.useMemo(() => {
    const hasCustomPlaceholder =
      Boolean(customComponents && Object.keys(customComponents).length > 0) &&
      hasTagOutsideCode(content, ['custom-component'], true);

    if (hasCustomPlaceholder) return true;
    if (allowedCustomComponentNames.length === 0) return false;
    return hasTagOutsideCode(content, allowedCustomComponentNames, false);
  }, [content, allowedCustomComponentNames, customComponents]);

  const shouldEnableRaw = allowHtml || hasSafeCustomTags;

  const sanitizeSchema = React.useMemo(() => {
    if (!defaultSchema) return null;
    return buildMarkdownSanitizeSchema(defaultSchema, allowHtml, allowedCustomComponentNames);
  }, [defaultSchema, allowHtml, allowedCustomComponentNames]);

  // Custom components for styling
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const components = React.useMemo<Record<string, React.ComponentType<any>>>(() => {
    const baseComponents: Record<string, React.ComponentType<any>> = {
      // Headers
      h1: ({ children }) => (
        <h1 className="scroll-m-20 text-4xl font-extrabold tracking-tight lg:text-5xl mb-4">
          {children}
        </h1>
      ),
      h2: ({ children }) => (
        <h2 className="scroll-m-20 border-b pb-2 text-3xl font-semibold tracking-tight first:mt-0 mt-8 mb-4">
          {children}
        </h2>
      ),
      h3: ({ children }) => (
        <h3 className="scroll-m-20 text-2xl font-semibold tracking-tight mt-6 mb-3">
          {children}
        </h3>
      ),
      h4: ({ children }) => (
        <h4 className="scroll-m-20 text-xl font-semibold tracking-tight mt-4 mb-2">
          {children}
        </h4>
      ),
      // Paragraph
      p: ({ children }) => (
        <p className="leading-7 [&:not(:first-child)]:mt-4">{children}</p>
      ),
      // Lists
      ul: ({ children }) => (
        <ul className="my-4 ml-6 list-disc [&>li]:mt-2">{children}</ul>
      ),
      ol: ({ children }) => (
        <ol className="my-4 ml-6 list-decimal [&>li]:mt-2">{children}</ol>
      ),
      // Blockquote
      blockquote: ({ children }) => (
        <blockquote className="mt-6 border-l-2 pl-6 italic text-muted-foreground">
          {children}
        </blockquote>
      ),
      // Code with syntax highlighting
      code: ({ className, children }) => {
        // Fenced code blocks (even without a language) always end with a trailing \n;
        // inline code does not.  Using only !className incorrectly treats no-language
        // fenced blocks as inline code.
        const isInline = !className && !String(children).endsWith('\n');
        if (isInline) {
          return (
            <code className="relative rounded bg-muted px-[0.3rem] py-[0.2rem] font-mono text-sm font-semibold">
              {children}
            </code>
          );
        }
        // Extract language from className (e.g., "language-javascript")
        const match = /language-(\w+)/.exec(className || '');
        const language = match ? match[1] : 'text';
        const codeString = String(children).replace(/\n$/, '');

        // Render Mermaid diagrams when enabled
        if (enableMermaid && language === 'mermaid') {
          return <MermaidDiagram code={codeString} theme={theme} />;
        }

        const currentHighlightStyle = highlightStyles ? highlightStyles[theme] : null;

        if (SyntaxHighlighter && currentHighlightStyle) {
          return (
            <div className="relative group">
              <div className="overflow-auto">
                <SyntaxHighlighter
                  language={language}
                  style={currentHighlightStyle}
                  customStyle={{
                    margin: 0,
                    borderRadius: '0',
                    fontSize: '0.875rem',
                  }}
                  showLineNumbers={false}
                >
                  {codeString}
                </SyntaxHighlighter>
              </div>
              <CopyButton text={codeString} />
            </div>
          );
        }
        return (
          <code className="relative bg-transparent font-mono text-sm">
            {children}
          </code>
        );
      },
      pre: ({ children }) => {
        // If using syntax highlighter, just render children (which will be the highlighted code)
        const currentHighlightStyle = highlightStyles ? highlightStyles[theme] : null;
        if (SyntaxHighlighter && currentHighlightStyle) {
          return (
            <div className="mb-4 mt-6">
              {children}
            </div>
          );
        }
        return (
          <pre className={cn(
            "mb-4 mt-6 overflow-auto py-4 px-4",
            theme === 'dark' ? 'bg-zinc-950 text-white' : 'bg-zinc-100 text-zinc-900'
          )}>
            {children}
          </pre>
        );
      },
      // Links
      a: ({ href, children }) => {
        const safeHref = href !== undefined ? sanitizeHref(href, '#') : undefined;
        const isExternal = Boolean(safeHref && /^https?:\/\//i.test(safeHref));
        return (
          <a
            href={safeHref}
            className="font-medium text-primary underline underline-offset-4 hover:no-underline"
            target={isExternal ? '_blank' : undefined}
            rel={isExternal ? 'noopener noreferrer' : undefined}
          >
            {children}
          </a>
        );
      },
      // Table
      table: ({ children }) => (
        <div className="my-6 w-full overflow-y-auto">
          <table className="w-full">{children}</table>
        </div>
      ),
      th: ({ children }) => (
        <th className="border px-4 py-2 text-left font-bold [&[align=center]]:text-center [&[align=right]]:text-right">
          {children}
        </th>
      ),
      td: ({ children }) => (
        <td className="border px-4 py-2 text-left [&[align=center]]:text-center [&[align=right]]:text-right">
          {children}
        </td>
      ),
      // Horizontal rule
      hr: () => <hr className="my-6 border-muted" />,
      img: ({ src, alt }) => {
        if (src && src.startsWith('/refast-component/')) {
          const componentId = src.substring(18);
          const childTree =
            customComponents && Object.prototype.hasOwnProperty.call(customComponents, componentId)
              ? customComponents[componentId]
              : undefined;
          if (childTree) {
            return <ComponentRenderer tree={childTree} />;
          }
          return null;
        }
        const safeSrc = sanitizeHref(src, undefined);
        if (!safeSrc) return null;
        return <img src={safeSrc} alt={alt} className="max-w-full h-auto rounded-md" />;
      },
    };

    // Dynamically register ONLY safe, allowed components from registry
    for (const name of allowedCustomComponentNames) {
      const lowerName = name.toLowerCase();
      if (baseComponents[lowerName] || DANGEROUS_MARKDOWN_COMPONENTS.has(lowerName)) {
        continue;
      }

      baseComponents[lowerName] = getCustomTagWrapper(name);
    }

    return baseComponents;
  }, [theme, SyntaxHighlighter, highlightStyles, enableMermaid, customComponents, allowedCustomComponentNames]);

  if (!ReactMarkdown) {
    // Loading state or fallback to raw content
    return (
      <div
        id={id}
        className={cn('prose prose-sm dark:prose-invert max-w-none', className)}
        style={style}
        data-refast-id={dataRefastId}
      >
        <pre className="whitespace-pre-wrap text-sm">{content}</pre>
      </div>
    );
  }

  const remarkPlugins: unknown[] = [];
  if (remarkGfm) remarkPlugins.push(remarkGfm);
  if (enableLatex && remarkMath) remarkPlugins.push(remarkMath);

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const rehypePlugins: any[] = [];
  // NEVER run rehypeRaw without immediately chaining rehypeSanitize after it
  if (shouldEnableRaw && rehypeRaw && rehypeSanitize && sanitizeSchema) {
    rehypePlugins.push(rehypeRaw, [rehypeSanitize, sanitizeSchema]);
  }
  if (enableLatex && rehypeKatex) {
    rehypePlugins.push([rehypeKatex, KATEX_SAFE_OPTIONS]);
  }

  return (
    <div
      id={id}
      className={cn('prose prose-sm dark:prose-invert max-w-none', className)}
      style={style}
      data-refast-id={dataRefastId}
    >
      <ReactMarkdown
        remarkPlugins={remarkPlugins}
        rehypePlugins={rehypePlugins.length > 0 ? rehypePlugins : undefined}
        components={components}
      >
        {processedContent}
      </ReactMarkdown>
    </div>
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

function ComponentBuildingIndicator({ name, children }: { name: string; children?: React.ReactNode }): React.ReactElement {
  return (
    <details open className="my-2 border border-muted/50 rounded-lg p-2 bg-muted/5 shadow-sm w-full">
      <summary className="cursor-pointer list-none flex items-center select-none outline-none">
        <Badge variant="secondary" className="flex items-center gap-1.5 font-mono text-xs cursor-pointer py-1 px-2.5">
          <Icon name="refresh-cw" className="h-3.5 w-3.5 text-muted-foreground" />
          Building {name}...
        </Badge>
      </summary>
      {children && (
        <div className="mt-2 text-xs text-muted-foreground font-mono max-h-[150px] overflow-y-auto w-full">
          {children}
        </div>
      )}
    </details>
  );
}

/**
 * Locate all fenced code blocks (``` / ~~~) and inline code spans (`...`) in Markdown content
 * so custom-component scanning never corrupts code examples.
 */
function findCodeRanges(content: string): Array<[number, number]> {
  const ranges: Array<[number, number]> = [];
  const len = content.length;
  let i = 0;

  while (i < len) {
    // Check for fenced code block at line start (up to 3 leading spaces)
    const atLineStart = i === 0 || content[i - 1] === '\n';
    if (atLineStart) {
      let j = i;
      let spaces = 0;
      while (j < len && content[j] === ' ' && spaces < 3) {
        j++;
        spaces++;
      }
      const fenceChar = content[j];
      if (fenceChar === '`' || fenceChar === '~') {
        let fenceLen = 0;
        while (j + fenceLen < len && content[j + fenceLen] === fenceChar) {
          fenceLen++;
        }
        // Info string for backtick fences cannot contain backticks
        const lineEnd = content.indexOf('\n', j + fenceLen);
        const infoEnd = lineEnd === -1 ? len : lineEnd;
        const infoStr = content.slice(j + fenceLen, infoEnd);
        if (fenceLen >= 3 && (fenceChar === '~' || !infoStr.includes('`'))) {
          const blockStart = i;
          let cursor = lineEnd === -1 ? len : lineEnd + 1;
          let blockEnd = len;

          while (cursor < len) {
            const nextNl = content.indexOf('\n', cursor);
            const curLineEnd = nextNl === -1 ? len : nextNl;
            const line = content.slice(cursor, curLineEnd);
            const closeMatch = /^ {0,3}(`{3,}|~{3,})[ \t]*\r?$/.exec(line);
            if (closeMatch && closeMatch[1][0] === fenceChar && closeMatch[1].length >= fenceLen) {
              blockEnd = nextNl === -1 ? len : nextNl + 1;
              break;
            }
            cursor = nextNl === -1 ? len : nextNl + 1;
          }

          ranges.push([blockStart, blockEnd]);
          i = blockEnd;
          continue;
        }
      }
    }

    // Check for inline code span (`...`)
    if (content[i] === '`') {
      const spanStart = i;
      let tickCount = 0;
      while (i < len && content[i] === '`') {
        tickCount++;
        i++;
      }
      // Search for matching exact run of `tickCount` backticks
      let searchIdx = i;
      let foundClose = -1;
      while (searchIdx < len) {
        const nextTick = content.indexOf('`', searchIdx);
        if (nextTick === -1) break;
        let closeCount = 0;
        while (nextTick + closeCount < len && content[nextTick + closeCount] === '`') {
          closeCount++;
        }
        if (closeCount === tickCount) {
          foundClose = nextTick + closeCount;
          break;
        }
        searchIdx = nextTick + closeCount;
      }
      if (foundClose !== -1) {
        ranges.push([spanStart, foundClose]);
        i = foundClose;
      }
      continue;
    }

    i++;
  }

  return ranges;
}

function isIndexInRanges(index: number, ranges: Array<[number, number]>): boolean {
  for (let r = 0; r < ranges.length; r++) {
    const [start, end] = ranges[r];
    if (index < start) return false;
    if (index >= start && index < end) return true;
  }
  return false;
}

/**
 * Find the closing `>` of an HTML/JSX opening tag starting at `tagStart` (`<`),
 * ignoring `>` characters that appear inside single- or double-quoted attribute values.
 */
function findTagEndQuoteAware(content: string, tagStart: number): number {
  let quote: '"' | "'" | null = null;
  for (let i = tagStart + 1; i < content.length; i++) {
    const ch = content[i];
    if (quote !== null) {
      if (ch === quote) {
        quote = null;
      }
    } else if (ch === '"' || ch === "'") {
      quote = ch;
    } else if (ch === '>') {
      return i;
    }
  }
  return -1;
}

/**
 * Check whether any of `tagNames` appears as an opening tag outside Markdown code blocks/spans.
 */
function hasTagOutsideCode(
  content: string,
  tagNames: string[],
  caseInsensitive: boolean
): boolean {
  if (!content || tagNames.length === 0) return false;
  const codeRanges = findCodeRanges(content);
  const tagNamesJoined = tagNames
    .map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('|');
  const flags = caseInsensitive ? 'gi' : 'g';
  const regex = new RegExp(`<(${tagNamesJoined})(?:\\s|/?>)`, flags);

  let match: RegExpExecArray | null;
  while ((match = regex.exec(content)) !== null) {
    if (!isIndexInRanges(match.index, codeRanges)) {
      return true;
    }
  }
  return false;
}

export function markOpenComponents(content: string, componentNames: string[]): string {
  if (!content || componentNames.length === 0) return content;

  const codeRanges = findCodeRanges(content);
  const tagNamesJoined = componentNames
    .map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('|');
  // Case-sensitive matching so PascalCase Refast tags are detected without touching lowercase HTML
  const regex = new RegExp(`</(${tagNamesJoined})\\s*>|<(${tagNamesJoined})(?:\\s|/?>)`, 'g');

  const tags: { type: 'open' | 'close'; name: string; index: number; length: number; endIndex: number }[] = [];
  let match: RegExpExecArray | null;
  while ((match = regex.exec(content)) !== null) {
    if (isIndexInRanges(match.index, codeRanges)) {
      continue;
    }

    if (match[1]) {
      tags.push({
        type: 'close',
        name: match[1].toLowerCase(),
        index: match.index,
        length: match[0].length,
        endIndex: match.index + match[0].length,
      });
    } else if (match[2]) {
      let isSelfClosing = false;
      const absTagEndIndex = findTagEndQuoteAware(content, match.index);

      if (absTagEndIndex !== -1) {
        const tagContent = content.substring(match.index, absTagEndIndex);
        if (tagContent.trim().endsWith('/')) {
          isSelfClosing = true;
        }
      }

      if (!isSelfClosing) {
        tags.push({
          type: 'open',
          name: match[2].toLowerCase(),
          index: match.index,
          length: match[0].length,
          endIndex: absTagEndIndex !== -1 ? absTagEndIndex + 1 : match.index + match[0].length,
        });
      }
    }
  }

  const stacks: Record<string, number[]> = {};

  tags.forEach((tag, idx) => {
    if (tag.type === 'open') {
      if (!stacks[tag.name]) {
        stacks[tag.name] = [];
      }
      stacks[tag.name].push(idx);
    } else {
      const stack = stacks[tag.name];
      if (stack && stack.length > 0) {
        stack.pop();
      }
    }
  });

  const unclosedTagIndices = new Set<number>();
  Object.values(stacks).forEach((stack) => {
    stack.forEach((idx) => unclosedTagIndices.add(idx));
  });

  if (unclosedTagIndices.size === 0) {
    return content;
  }

  let result = '';
  let lastIdx = 0;

  tags.forEach((tag, idx) => {
    if (unclosedTagIndices.has(idx)) {
      const insertPos = tag.index + 1 + tag.name.length;
      result += content.substring(lastIdx, insertPos) + ' data-building="true"';
      lastIdx = insertPos;
    }
  });
  result += content.substring(lastIdx);
  return result;
}
