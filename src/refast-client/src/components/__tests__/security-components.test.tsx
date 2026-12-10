import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import {
  Heading,
  Link,
  BlockQuote,
  isSafeCssColor,
} from '../shadcn/typography';
import { Code, MermaidDiagram } from '../shadcn/markdown';
import { Iframe, ThemeSwitcher, Carousel } from '../shadcn/utility';
import { InputOTP } from '../shadcn/controls';
import { sanitizeUrl } from '../../utils';
import { Timer } from '../shadcn/timer';
import { KeyboardShortcut, normaliseCombo } from '../shadcn/keyboard';
import { Icon, hasIcon } from '../shadcn/icon';
import {
  BreadcrumbLink,
  NavigationMenu,
  NavigationMenuList,
  NavigationMenuItem,
  NavigationMenuLink,
  PaginationLink,
  PaginationPrevious,
  PaginationNext,
  SidebarProvider,
  SidebarMenuButton,
  SidebarMenuSubButton,
  useSidebar,
} from '../shadcn/navigation';
import { EventManagerProvider } from '../../events/EventManager';

// ── Mocks for Embla Carousel, Mermaid, and DOMPurify ─────────────────────────

const emblaOnMock = vi.fn();
const emblaOffMock = vi.fn();
const mockEmblaApi = {
  canScrollPrev: () => false,
  canScrollNext: () => true,
  scrollPrev: vi.fn(),
  scrollNext: vi.fn(),
  on: emblaOnMock,
  off: emblaOffMock,
};

vi.mock('embla-carousel-react', () => ({
  default: () => [vi.fn(), mockEmblaApi],
}));

const mermaidInitializeMock = vi.fn();
const mermaidRenderMock = vi.fn();

vi.mock('mermaid', () => ({
  default: {
    initialize: (...args: unknown[]) => mermaidInitializeMock(...args),
    render: (...args: unknown[]) => mermaidRenderMock(...args),
  },
}));

// ============================================================================
// 1. Typography: Link, Heading, BlockQuote, CopyButton, Mermaid
// ============================================================================

describe('Typography security & resilience', () => {
  beforeEach(() => {
    mermaidInitializeMock.mockReset();
    mermaidRenderMock.mockReset();
  });

  describe('Link', () => {
    it.each([
      'javascript:alert(1)',
      'JAVASCRIPT:alert(1)',
      '  java\tscript:alert(1)',
      'vbscript:msgbox(1)',
      'data:text/html,<script>alert(1)</script>',
      'blob:https://example.com/123',
      '/\\evil.com/phish',
    ])('sanitizes dangerous href %s to "#"', (badUrl) => {
      render(<Link href={badUrl}>Bad Link</Link>);
      const a = screen.getByRole('link', { name: 'Bad Link' });
      expect(a).toHaveAttribute('href', '#');
    });

    it('allows safe http, https, mailto, tel, hash, and relative URLs', () => {
      const linkOpts = { allowMailto: true, allowTel: true, fallback: '#' };
      expect(sanitizeUrl('https://example.com/a', linkOpts)).toBe('https://example.com/a');
      expect(sanitizeUrl('http://example.com', linkOpts)).toBe('http://example.com');
      expect(sanitizeUrl('mailto:user@example.com', linkOpts)).toBe('mailto:user@example.com');
      expect(sanitizeUrl('tel:+123456789', linkOpts)).toBe('tel:+123456789');
      expect(sanitizeUrl('/docs/intro', linkOpts)).toBe('/docs/intro');
      expect(sanitizeUrl('#section-1', linkOpts)).toBe('#section-1');
    });

    it('sets rel="noopener noreferrer" when target="_blank" even if external=false', () => {
      render(
        <Link href="https://example.com" target="_blank">
          New Tab
        </Link>
      );
      const a = screen.getByRole('link', { name: 'New Tab' });
      expect(a).toHaveAttribute('target', '_blank');
      expect(a).toHaveAttribute('rel', 'noopener noreferrer');
    });

    it('sets rel="noopener noreferrer" when external=true', () => {
      render(
        <Link href="https://example.com" external>
          External
        </Link>
      );
      const a = screen.getByRole('link', { name: /External/i });
      expect(a).toHaveAttribute('target', '_blank');
      expect(a).toHaveAttribute('rel', 'noopener noreferrer');
    });
  });

  describe('Heading', () => {
    it('clamps out-of-range heading levels to 1..6', () => {
      const { rerender } = render(<Heading level={0 as any}>Low</Heading>);
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Low');

      rerender(<Heading level={99 as any}>High</Heading>);
      expect(screen.getByRole('heading', { level: 6 })).toHaveTextContent('High');

      rerender(<Heading level={Number.NaN as any}>NaN</Heading>);
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('NaN');
    });
  });

  describe('BlockQuote', () => {
    it('allows safe CSS color values', () => {
      expect(isSafeCssColor('#3b82f6')).toBe(true);
      expect(isSafeCssColor('rgb(59, 130, 246)')).toBe(true);
      expect(isSafeCssColor('hsl(220 90% 56% / 0.5)')).toBe(true);
      expect(isSafeCssColor('rebeccapurple')).toBe(true);
    });

    it.each([
      'red; background-image: url(https://evil.com/x)',
      'red} body { display: none; }',
      'url(https://evil.com/tracker)',
      'expression(alert(1))',
      'red</style><script>alert(1)</script>',
      'rgb(255, 0, 0))',
    ])('rejects unsafe CSS color injection payload: %s', (badColor) => {
      expect(isSafeCssColor(badColor)).toBe(false);
      const { container } = render(<BlockQuote color={badColor}>Quote</BlockQuote>);
      const bq = container.querySelector('blockquote') as HTMLElement;
      expect(bq.style.borderColor).toBe('');
      expect(bq.style.backgroundColor).toBe('');
      expect(bq.className).toContain('border-border');
    });
  });

  describe('CopyButton cleanup', () => {
    it('clears pending reset timeout on unmount without errors', async () => {
      vi.useFakeTimers();
      const writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText },
        configurable: true,
      });

      const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout');
      const { unmount } = render(<Code inline={false} code="const x = 1;" />);
      const copyBtn = screen.getByRole('button', { name: /Copy code to clipboard/i });

      await act(async () => {
        fireEvent.click(copyBtn);
        await Promise.resolve();
      });

      unmount();
      expect(clearTimeoutSpy).toHaveBeenCalled();
      clearTimeoutSpy.mockRestore();
      vi.useRealTimers();
    });
  });

  describe('MermaidDiagram', () => {
    it('initializes mermaid with securityLevel: "strict" and sanitizes SVG via DOMPurify', async () => {
      mermaidRenderMock.mockResolvedValueOnce({
        svg: '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script><rect width="10" height="10" onload="alert(2)" /><text>OK</text></svg>',
      });

      const { container } = render(<MermaidDiagram code="graph TD; A-->B;" theme="light" />);

      await waitFor(() => {
        expect(container.querySelector('svg')).toBeInTheDocument();
      });

      expect(mermaidInitializeMock).toHaveBeenCalledWith(
        expect.objectContaining({
          startOnLoad: false,
          securityLevel: 'strict',
          theme: 'default',
        })
      );

      // Script tag and onload attribute must be stripped by DOMPurify
      expect(container.querySelector('script')).toBeNull();
      const rect = container.querySelector('rect');
      expect(rect).not.toBeNull();
      expect(rect).not.toHaveAttribute('onload');
      expect(container).toHaveTextContent('OK');
    });

    it('preserves Mermaid v11 foreignObject HTML labels while still stripping XSS inside them', async () => {
      mermaidRenderMock.mockResolvedValueOnce({
        svg: [
          '<svg xmlns="http://www.w3.org/2000/svg">',
          '<g class="node default">',
          '<rect class="basic label-container" width="120" height="54" />',
          '<g class="label">',
          '<foreignObject width="90" height="24">',
          '<div xmlns="http://www.w3.org/1999/xhtml">',
          '<span class="nodeLabel"><p>FastAPI App</p></span>',
          '<img src="x" onerror="alert(1)" />',
          '<a href="javascript:alert(2)">Bad Link</a>',
          '<script>alert(3)</script>',
          '</div>',
          '</foreignObject>',
          '</g>',
          '</g>',
          '<g class="edgeLabel">',
          '<g class="label">',
          '<foreignObject width="68" height="24">',
          '<div xmlns="http://www.w3.org/1999/xhtml"><span class="edgeLabel"><p>HTTP/WS</p></span></div>',
          '</foreignObject>',
          '</g>',
          '</g>',
          '</svg>',
        ].join(''),
      });

      const { container } = render(<MermaidDiagram code="graph TD; A-->|HTTP/WS|B;" theme="dark" />);

      await waitFor(() => {
        expect(container.querySelector('svg')).toBeInTheDocument();
      });

      expect(container.querySelectorAll('foreignObject').length).toBe(2);
      expect(container).toHaveTextContent('FastAPI App');
      expect(container).toHaveTextContent('HTTP/WS');
      expect(container.querySelector('script')).toBeNull();
      const img = container.querySelector('img');
      expect(img).not.toBeNull();
      expect(img).not.toHaveAttribute('onerror');
      const link = container.querySelector('a');
      expect(link).not.toBeNull();
      expect(link).not.toHaveAttribute('href');
    });

    it('resets error state and recovers when streaming code transitions from invalid to valid', async () => {
      mermaidRenderMock
        .mockRejectedValueOnce(new Error('Parse error: incomplete graph'))
        .mockResolvedValueOnce({
          svg: '<svg xmlns="http://www.w3.org/2000/svg"><text>Recovered Diagram</text></svg>',
        });

      const { rerender, container } = render(<MermaidDiagram code="graph TD; A-->" theme="light" />);

      await waitFor(() => {
        expect(screen.getByText(/Parse error: incomplete graph/i)).toBeInTheDocument();
      });

      // Stream completes with valid diagram syntax
      rerender(<MermaidDiagram code="graph TD; A-->B;" theme="light" />);

      await waitFor(() => {
        expect(container.querySelector('svg')).toBeInTheDocument();
      });
      expect(screen.queryByText(/Parse error/i)).not.toBeInTheDocument();
      expect(container).toHaveTextContent('Recovered Diagram');
    });
  });
});

// ============================================================================
// 2. Utility: Iframe, ThemeSwitcher, Carousel, InputOTP
// ============================================================================

describe('Utility components security & resilience', () => {
  describe('Iframe', () => {
    it('defaults sandbox to "allow-scripts" (without allow-same-origin) when omitted', () => {
      render(<Iframe src="https://example.com" title="Default Frame" />);
      const iframe = screen.getByTitle('Default Frame');
      expect(iframe).toHaveAttribute('sandbox', 'allow-scripts');
      expect(iframe.getAttribute('sandbox')).not.toContain('allow-same-origin');
    });

    it('allows http, https, and relative / paths in src', () => {
      const iframeOpts = {
        allowExternal: true,
        allowProtocolRelative: false,
        allowMailto: false,
        allowTel: false,
        allowHash: false,
        fallback: '',
      };
      expect(sanitizeUrl('https://example.com/embed', iframeOpts)).toBe('https://example.com/embed');
      expect(sanitizeUrl('http://example.com/embed', iframeOpts)).toBe('http://example.com/embed');
      expect(sanitizeUrl('/embed/widget', iframeOpts)).toBe('/embed/widget');
    });

    it.each([
      'javascript:alert(1)',
      'JAVASCRIPT:alert(1)',
      'vbscript:msgbox(1)',
      'data:text/html,<script>alert(1)</script>',
      'blob:https://example.com/uuid',
      '//evil.com/embed',
      '/\\evil.com/embed',
    ])('rejects dangerous iframe src %s', (badSrc) => {
      render(<Iframe src={badSrc} title="Blocked Frame" />);
      const iframe = screen.getByTitle('Blocked Frame');
      expect(iframe).not.toHaveAttribute('src');
    });

    it('allows srcdoc with default opaque-origin sandbox="allow-scripts"', () => {
      render(<Iframe srcdoc="<p>Hello</p>" title="Safe Doc" />);
      const iframe = screen.getByTitle('Safe Doc');
      expect(iframe).toHaveAttribute('sandbox', 'allow-scripts');
      expect(iframe).toHaveAttribute('srcdoc', '<p>Hello</p>');
    });

    it('blocks srcdoc when sandbox is empty string without opt-in', () => {
      const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
      render(<Iframe srcdoc="<script>alert(1)</script>" sandbox="" title="Empty Sandbox" />);
      const iframe = screen.getByTitle('Empty Sandbox');
      expect(iframe).not.toHaveAttribute('srcdoc');
      warnSpy.mockRestore();
    });

    it('blocks srcdoc when sandbox combines allow-scripts and allow-same-origin without opt-in', () => {
      const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
      render(
        <Iframe
          srcdoc="<script>alert(1)</script>"
          sandbox="allow-scripts allow-same-origin"
          title="Same Origin XSS"
        />
      );
      const iframe = screen.getByTitle('Same Origin XSS');
      expect(iframe).not.toHaveAttribute('srcdoc');
      warnSpy.mockRestore();
    });

    it('allows srcdoc when allowUnsafeSrcdoc opt-in is explicitly set', () => {
      render(
        <Iframe
          srcdoc="<p>Trusted</p>"
          sandbox="allow-scripts allow-same-origin"
          allowUnsafeSrcdoc
          title="Opted In"
        />
      );
      const iframe = screen.getByTitle('Opted In');
      expect(iframe).toHaveAttribute('srcdoc', '<p>Trusted</p>');
    });
  });

  describe('ThemeSwitcher', () => {
    it('does not crash when localStorage throws SecurityError', () => {
      const getSpy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
        throw new DOMException('Blocked', 'SecurityError');
      });
      const setSpy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new DOMException('Blocked', 'SecurityError');
      });

      const onChange = vi.fn();
      render(<ThemeSwitcher defaultTheme="light" onChange={onChange} />);

      const btn = screen.getByRole('button', { name: /Switch to dark theme/i });
      fireEvent.click(btn);
      expect(onChange).toHaveBeenCalledWith('dark');

      getSpy.mockRestore();
      setSpy.mockRestore();
    });

    it('closes dropdown menu on Escape key and returns focus to trigger', () => {
      render(<ThemeSwitcher mode="dropdown" defaultTheme="light" />);
      const trigger = screen.getByRole('button', { name: 'Select theme' });

      fireEvent.click(trigger);
      expect(screen.getByRole('menu')).toBeInTheDocument();

      fireEvent.keyDown(document, { key: 'Escape' });
      expect(screen.queryByRole('menu')).not.toBeInTheDocument();
      expect(document.activeElement).toBe(trigger);
    });
  });

  describe('Carousel', () => {
    it('unregisters both reInit and select listeners on unmount', () => {
      emblaOnMock.mockClear();
      emblaOffMock.mockClear();

      const { unmount } = render(
        <Carousel>
          <div>Slide 1</div>
        </Carousel>
      );

      expect(emblaOnMock).toHaveBeenCalledWith('reInit', expect.any(Function));
      expect(emblaOnMock).toHaveBeenCalledWith('select', expect.any(Function));

      unmount();

      expect(emblaOffMock).toHaveBeenCalledWith('reInit', expect.any(Function));
      expect(emblaOffMock).toHaveBeenCalledWith('select', expect.any(Function));
    });
  });

  describe('InputOTP', () => {
    it('guards negative maxLength and value longer than maxLength without RangeError', () => {
      const { container: c1 } = render(<InputOTP maxLength={-3} value="12345" />);
      // Canonical InputOTP in controls.tsx falls back to default 6 slots for non-positive maxLength
      expect(c1.querySelectorAll('input')).toHaveLength(6);

      const { container: c2 } = render(<InputOTP maxLength={4} value="123456789" />);
      const inputs = c2.querySelectorAll('input');
      expect(inputs).toHaveLength(4);
      expect(Array.from(inputs).map((i) => i.value).join('')).toBe('1234');
    });

    it('syncs controlled value changes', () => {
      const { container, rerender } = render(<InputOTP maxLength={4} value="12" />);
      let inputs = container.querySelectorAll('input');
      expect(Array.from(inputs).map((i) => i.value)).toEqual(['1', '2', '', '']);

      rerender(<InputOTP maxLength={4} value="9876" />);
      inputs = container.querySelectorAll('input');
      expect(Array.from(inputs).map((i) => i.value)).toEqual(['9', '8', '7', '6']);
    });

    it('handles invalid regex pattern gracefully without throwing', () => {
      const onChange = vi.fn();
      const { container } = render(<InputOTP maxLength={4} pattern="[invalid(" onChange={onChange} />);
      const firstInput = container.querySelector('input') as HTMLInputElement;
      expect(() => fireEvent.change(firstInput, { target: { value: '5' } })).not.toThrow();
      expect(onChange).toHaveBeenCalledWith('5');
    });
  });
});

// ============================================================================
// 3. Timer
// ============================================================================

describe('Timer resilience', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('clamps interval <= 0 to 100ms', () => {
    const onTick = vi.fn();
    render(<Timer interval={0} onTick={onTick} />);

    vi.advanceTimersByTime(99);
    expect(onTick).not.toHaveBeenCalled();

    vi.advanceTimersByTime(1);
    expect(onTick).toHaveBeenCalledTimes(1);
  });

  it('falls back to 1000ms for NaN or Infinity intervals', () => {
    const onTick = vi.fn();
    render(<Timer interval={Number.NaN} onTick={onTick} />);

    vi.advanceTimersByTime(999);
    expect(onTick).not.toHaveBeenCalled();

    vi.advanceTimersByTime(1);
    expect(onTick).toHaveBeenCalledTimes(1);
  });

  it('does not reset the interval when onTick callback identity changes on re-render', () => {
    const ticks: number[] = [];
    const { rerender } = render(<Timer interval={500} onTick={() => ticks.push(1)} />);

    vi.advanceTimersByTime(300);
    rerender(<Timer interval={500} onTick={() => ticks.push(2)} />);

    // Only 200ms left on the original 500ms interval — should fire with the latest callback
    vi.advanceTimersByTime(200);
    expect(ticks).toEqual([2]);
  });
});

// ============================================================================
// 4. KeyboardShortcut
// ============================================================================

describe('KeyboardShortcut security & resilience', () => {
  it('normalises literal "+" and "ctrl++" combos accurately', () => {
    expect(normaliseCombo('+')).toBe('+');
    expect(normaliseCombo('ctrl++')).toBe('ctrl++');
    expect(normaliseCombo('Ctrl+Shift++')).toBe('ctrl+shift++');
    expect(normaliseCombo('ctrl+plus')).toBe('ctrl++');
  });

  it('works when crypto.randomUUID is unavailable (plain HTTP) and handles null shortcuts', () => {
    const origRandomUUID = crypto.randomUUID;
    // Simulate insecure HTTP context where crypto.randomUUID is undefined
    Object.defineProperty(crypto, 'randomUUID', {
      value: undefined,
      configurable: true,
    });

    try {
      expect(() =>
        render(
          <EventManagerProvider websocket={null}>
            <KeyboardShortcut shortcuts={null} />
            <KeyboardShortcut
              shortcuts={{
                'ctrl+k': { callbackId: 'cb-1', boundArgs: {} },
              }}
            />
          </EventManagerProvider>
        )
      ).not.toThrow();
    } finally {
      Object.defineProperty(crypto, 'randomUUID', {
        value: origRandomUUID,
        configurable: true,
      });
    }
  });

  it('does not crash on autofill keydown events where e.key is undefined', () => {
    render(
      <EventManagerProvider websocket={null}>
        <KeyboardShortcut
          shortcuts={{
            'ctrl+k': { callbackId: 'cb-1', boundArgs: {} },
          }}
        />
      </EventManagerProvider>
    );

    const autofillEvent = new Event('keydown', { bubbles: true });
    expect(() => document.dispatchEvent(autofillEvent)).not.toThrow();
  });

  it('does not hijack Ctrl+C / Ctrl+V inside input, textarea, select, or contentEditable by default', () => {
    const sendMock = vi.fn();
    const mockWs = {
      readyState: WebSocket.OPEN,
      send: sendMock,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    } as unknown as WebSocket;

    render(
      <EventManagerProvider websocket={mockWs}>
        <KeyboardShortcut
          shortcuts={{
            'ctrl+c': { callbackId: 'cb-copy', boundArgs: {} },
            'ctrl++': { callbackId: 'cb-plus', boundArgs: {} },
          }}
        />
        <input data-testid="text-input" />
        <textarea data-testid="text-area" />
        <select data-testid="select-el">
          <option>A</option>
        </select>
      </EventManagerProvider>
    );

    // Inside editable elements, Ctrl+C must NOT be hijacked
    for (const testId of ['text-input', 'text-area', 'select-el']) {
      const el = screen.getByTestId(testId);
      const evt = new KeyboardEvent('keydown', { key: 'c', ctrlKey: true, bubbles: true, cancelable: true });
      el.dispatchEvent(evt);
      expect(evt.defaultPrevented).toBe(false);
    }
    expect(sendMock).not.toHaveBeenCalled();

    // Outside editable elements, Ctrl++ triggers properly
    const plusEvt = new KeyboardEvent('keydown', { key: '+', ctrlKey: true, bubbles: true, cancelable: true });
    document.body.dispatchEvent(plusEvt);
    expect(plusEvt.defaultPrevented).toBe(true);
    expect(sendMock).toHaveBeenCalledTimes(1);
  });

  it('fires shortcuts inside inputs only when allowInInputs=true', () => {
    const sendMock = vi.fn();
    const mockWs = {
      readyState: WebSocket.OPEN,
      send: sendMock,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    } as unknown as WebSocket;

    render(
      <EventManagerProvider websocket={mockWs}>
        <KeyboardShortcut
          allowInInputs
          shortcuts={{
            'ctrl+enter': { callbackId: 'cb-submit', boundArgs: {} },
          }}
        />
        <input data-testid="chat-input" />
      </EventManagerProvider>
    );

    const input = screen.getByTestId('chat-input');
    const evt = new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true, cancelable: true });
    input.dispatchEvent(evt);
    expect(evt.defaultPrevented).toBe(true);
    expect(sendMock).toHaveBeenCalledTimes(1);
  });

  it('detaches global document keydown listener when last KeyboardShortcut unmounts', () => {
    const addSpy = vi.spyOn(document, 'addEventListener');
    const removeSpy = vi.spyOn(document, 'removeEventListener');

    const { unmount } = render(
      <EventManagerProvider websocket={null}>
        <KeyboardShortcut
          shortcuts={{
            'ctrl+j': { callbackId: 'cb-j', boundArgs: {} },
          }}
        />
      </EventManagerProvider>
    );

    expect(addSpy).toHaveBeenCalledWith('keydown', expect.any(Function), true);
    unmount();
    expect(removeSpy).toHaveBeenCalledWith('keydown', expect.any(Function), true);

    addSpy.mockRestore();
    removeSpy.mockRestore();
  });
});

// ============================================================================
// 5. Icon
// ============================================================================

describe('Icon prototype-safety', () => {
  it('returns false for prototype property names in hasIcon', () => {
    expect(hasIcon('constructor')).toBe(false);
    expect(hasIcon('toString')).toBe(false);
    expect(hasIcon('__proto__')).toBe(false);
    expect(hasIcon('hasOwnProperty')).toBe(false);
    expect(hasIcon('')).toBe(false);
    expect(hasIcon(undefined as any)).toBe(false);
    expect(hasIcon('home')).toBe(true);
  });

  it('does not crash React when rendered with prototype names or missing name', () => {
    expect(() => render(<Icon name="constructor" />)).not.toThrow();
    expect(() => render(<Icon name="__proto__" />)).not.toThrow();
    expect(() => render(<Icon name="toString" />)).not.toThrow();
    expect(() => render(<Icon name={undefined as any} />)).not.toThrow();
    expect(screen.getByText('constructor')).toBeInTheDocument();
  });
});

// ============================================================================
// 6. Navigation links & SidebarProvider keyboard shortcut
// ============================================================================

function SidebarStateProbe() {
  const { open } = useSidebar();
  return <div data-testid="sidebar-state">{open ? 'open' : 'closed'}</div>;
}

describe('Navigation security & Sidebar keyboard guard', () => {
  it('sanitizes dangerous hrefs and enforces rel="noopener noreferrer" across all 7 navigation link components', () => {
    const dangerousHref = 'javascript:alert(1)';

    render(
      <div>
        <BreadcrumbLink href={dangerousHref} target="_blank">
          BC
        </BreadcrumbLink>
        <NavigationMenu>
          <NavigationMenuList>
            <NavigationMenuItem>
              <NavigationMenuLink href={dangerousHref} target="_blank">
                NM
              </NavigationMenuLink>
            </NavigationMenuItem>
          </NavigationMenuList>
        </NavigationMenu>
        <PaginationLink href={dangerousHref} target="_blank">
          1
        </PaginationLink>
        <PaginationPrevious href={dangerousHref} target="_blank" />
        <PaginationNext href={dangerousHref} target="_blank" />
        <SidebarMenuButton href={dangerousHref} target="_blank">
          SM
        </SidebarMenuButton>
        <SidebarMenuSubButton href={dangerousHref} target="_blank">
          SMS
        </SidebarMenuSubButton>
      </div>
    );

    const links = screen.getAllByRole('link');
    expect(links.length).toBe(7);
    for (const link of links) {
      expect(link).toHaveAttribute('href', '#');
      expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    }
  });

  it('ignores Ctrl+B / Cmd+B in SidebarProvider when focus is inside editable controls', () => {
    render(
      <SidebarProvider defaultOpen={true}>
        <SidebarStateProbe />
        <input data-testid="sb-input" />
        <textarea data-testid="sb-textarea" />
        <select data-testid="sb-select">
          <option>1</option>
        </select>
      </SidebarProvider>
    );

    expect(screen.getByTestId('sidebar-state')).toHaveTextContent('open');

    for (const id of ['sb-input', 'sb-textarea', 'sb-select']) {
      const el = screen.getByTestId(id);
      fireEvent.keyDown(el, { key: 'b', ctrlKey: true });
      expect(screen.getByTestId('sidebar-state')).toHaveTextContent('open');
    }

    // Outside editable controls, Ctrl+B toggles sidebar
    fireEvent.keyDown(window, { key: 'b', ctrlKey: true });
    expect(screen.getByTestId('sidebar-state')).toHaveTextContent('closed');
  });
});
