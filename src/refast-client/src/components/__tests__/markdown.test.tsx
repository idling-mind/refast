import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { sanitize } from 'hast-util-sanitize';
import { defaultSchema } from 'rehype-sanitize';
import {
  Markdown,
  markOpenComponents,
  buildMarkdownSanitizeSchema,
  sanitizeMarkdownComponentProps,
  DANGEROUS_MARKDOWN_COMPONENTS,
} from '../shadcn/typography';
import '../register-full';
import { EventManagerProvider } from '../../events/EventManager';

describe('Markdown Component', () => {
  it('renders raw content or mock correctly', () => {
    const { container } = render(<Markdown content="Hello **world**" />);
    const pre = container.querySelector('pre');
    if (pre) {
      expect(pre).toHaveTextContent('Hello **world**');
    } else {
      const mockEl = screen.getByTestId('mocked-react-markdown');
      expect(mockEl).toBeInTheDocument();
    }
  });

  it('renders parsed rich markdown content after libraries load', async () => {
    render(<Markdown content="Hello **world**" />);
    const mockEl = await screen.findByTestId('mocked-react-markdown');
    expect(mockEl).toBeInTheDocument();
    expect(mockEl).toHaveTextContent('Hello **world**');
  });

  it('renders custom components using customComponents mapping', async () => {
    const customComponents = {
      'custom_btn_1': {
        type: 'Button',
        props: {},
        children: ['Test Button']
      }
    };
    
    const markdownContent = 'Click this button: ![Button](/refast-component/custom_btn_1)';
    
    render(
      <EventManagerProvider websocket={null}>
        <Markdown content={markdownContent} customComponents={customComponents} />
      </EventManagerProvider>
    );
    
    const button = await screen.findByRole('button', { name: /Test Button/i });
    expect(button).toBeInTheDocument();
  });

  it('renders a building indicator for unclosed custom component tags during streaming', async () => {
    const markdownContent = 'Streaming a button: <Button>Click me';
    render(
      <EventManagerProvider websocket={null}>
        <Markdown content={markdownContent} />
      </EventManagerProvider>
    );

    const indicator = await screen.findByText(/Building/i);
    expect(indicator).toBeInTheDocument();
    expect(indicator).toHaveTextContent('Building Button...');
    
    const streamingText = screen.getByText('Click me');
    expect(streamingText).toBeInTheDocument();
  });

  it('renders the actual component once the custom tag is closed', async () => {
    const markdownContent = 'Finished streaming: <Button>Fully Built Button</Button>';
    render(
      <EventManagerProvider websocket={null}>
        <Markdown content={markdownContent} />
      </EventManagerProvider>
    );

    const button = await screen.findByRole('button', { name: /Fully Built Button/i });
    expect(button).toBeInTheDocument();
    
    expect(screen.queryByText(/Building Button.../i)).not.toBeInTheDocument();
  });

  it('blocks dangerous Refast components like Iframe, Form, Timer, KeyboardShortcut in Markdown', async () => {
    for (const dangerous of ['iframe', 'form', 'timer', 'keyboardshortcut', 'fileuploader']) {
      expect(DANGEROUS_MARKDOWN_COMPONENTS.has(dangerous)).toBe(true);
    }

    render(
      <EventManagerProvider websocket={null}>
        <Markdown content='<Iframe srcdoc="<script>alert(1)</script>" title="XSS Frame" />' />
      </EventManagerProvider>
    );

    await screen.findByTestId('mocked-react-markdown');
    expect(screen.queryByTitle('XSS Frame')).not.toBeInTheDocument();
  });

  it('restricts embedded components to allowedComponents when provided', async () => {
    render(
      <EventManagerProvider websocket={null}>
        <Markdown
          content="<Button>Disallowed</Button>"
          allowedComponents={['Badge', 'Iframe']}
        />
      </EventManagerProvider>
    );

    await screen.findByTestId('mocked-react-markdown');
    expect(screen.queryByRole('button', { name: /Disallowed/i })).not.toBeInTheDocument();
  });

  it('blocks prototype lookup on /refast-component/constructor', async () => {
    render(
      <EventManagerProvider websocket={null}>
        <Markdown
          content="![x](/refast-component/constructor)"
          customComponents={{}}
        />
      </EventManagerProvider>
    );

    await screen.findByTestId('mocked-react-markdown');
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
});

describe('Markdown XSS sanitization & markOpenComponents', () => {
  it('strips dangerous props before passing to ComponentRenderer', () => {
    const cleaned = sanitizeMarkdownComponentProps({
      variant: 'default',
      onclick: 'alert(1)',
      onClick: () => {},
      onError: 'alert(1)',
      formatter: 'alert(1)',
      tickFormatter: 'alert(1)',
      tick_formatter: 'alert(1)',
      labelFormatter: 'alert(1)',
      label_formatter: 'alert(1)',
      srcdoc: '<script>alert(1)</script>',
      srcDoc: '<script>alert(1)</script>',
      dangerouslySetInnerHTML: { __html: '<img onerror=alert(1)>' },
      jsFunction: 'alert(1)',
      boundMethod: 'insertAdjacentHTML',
      forgedAction: { callbackId: 'cb-1', boundArgs: {} },
      forgedJs: { jsFunction: 'alert(1)' },
      href: 'javascript:alert(1)',
      src: 'javascript:alert(1)',
    });

    expect(cleaned).toEqual({
      variant: 'default',
      href: '#',
    });
  });

  it('buildMarkdownSanitizeSchema strips XSS tags, on* handlers, and dangerous URLs', () => {
    const schema = buildMarkdownSanitizeSchema(defaultSchema, false, ['Button', 'Iframe']);

    // Dangerous component Iframe must NOT be in tagNames even if passed in
    expect(schema.tagNames).not.toContain('iframe');
    expect(schema.tagNames).not.toContain('script');
    expect(schema.tagNames).not.toContain('style');
    expect(schema.tagNames).not.toContain('svg');
    expect(schema.tagNames).not.toContain('details');
    expect(schema.tagNames).not.toContain('form');
    expect(schema.tagNames).toContain('button');

    // Run real hast-util-sanitize against a HAST tree containing XSS vectors
    const hostileTree = {
      type: 'root' as const,
      children: [
        {
          type: 'element' as const,
          tagName: 'script',
          properties: {},
          children: [{ type: 'text' as const, value: 'alert(1)' }],
        },
        {
          type: 'element' as const,
          tagName: 'style',
          properties: {},
          children: [{ type: 'text' as const, value: 'body{display:none}' }],
        },
        {
          type: 'element' as const,
          tagName: 'iframe',
          properties: { srcDoc: '<script>alert(1)</script>' },
          children: [],
        },
        {
          type: 'element' as const,
          tagName: 'svg',
          properties: { onLoad: 'alert(1)' },
          children: [{ type: 'element' as const, tagName: 'script', properties: {}, children: [] }],
        },
        {
          type: 'element' as const,
          tagName: 'details',
          properties: { open: true, onToggle: 'alert(1)' },
          children: [{ type: 'text' as const, value: 'details text' }],
        },
        {
          type: 'element' as const,
          tagName: 'img',
          properties: { src: 'https://example.com/a.png', onError: 'alert(1)' },
          children: [],
        },
        {
          type: 'element' as const,
          tagName: 'a',
          properties: { href: 'javascript:alert(1)' },
          children: [{ type: 'text' as const, value: 'click' }],
        },
        {
          type: 'element' as const,
          tagName: 'button',
          properties: { variant: 'outline', onClick: 'alert(1)', formatter: 'alert(1)' },
          children: [{ type: 'text' as const, value: 'SafeBtn' }],
        },
      ],
    };

    const sanitized = sanitize(hostileTree as any, schema) as any;
    const serialized = JSON.stringify(sanitized);

    expect(serialized).not.toContain('alert(1)');
    expect(serialized).not.toContain('body{display:none}');
    expect(serialized).not.toContain('"tagName":"script"');
    expect(serialized).not.toContain('"tagName":"style"');
    expect(serialized).not.toContain('"tagName":"iframe"');
    expect(serialized).not.toContain('"tagName":"svg"');
    expect(serialized).not.toContain('"tagName":"details"');
    expect(serialized).not.toContain('onError');
    expect(serialized).not.toContain('onClick');
    expect(serialized).not.toContain('formatter');
    expect(serialized).not.toContain('javascript:');

    // Safe Button with variant attribute is preserved
    const btnNode = sanitized.children.find((n: any) => n.tagName === 'button');
    expect(btnNode).toBeDefined();
    expect(btnNode.properties.variant).toBe('outline');
  });

  it('markOpenComponents skips fenced code blocks, inline code spans, and handles quoted ">"', () => {
    const withFenced = '```jsx\n<Button>example\n```\nNormal text';
    expect(markOpenComponents(withFenced, ['Button'])).toBe(withFenced);

    const withUnclosedFence = '```jsx\n<Button>streaming code';
    expect(markOpenComponents(withUnclosedFence, ['Button'])).toBe(withUnclosedFence);

    const withInlineCode = 'Use `<Button>` in your app';
    expect(markOpenComponents(withInlineCode, ['Button'])).toBe(withInlineCode);

    const withQuotedGtSelfClosing = '<Button label="a > b" />';
    expect(markOpenComponents(withQuotedGtSelfClosing, ['Button'])).toBe(withQuotedGtSelfClosing);

    const withQuotedGtClosed = '<Button label="a > b">Click</Button>';
    expect(markOpenComponents(withQuotedGtClosed, ['Button'])).toBe(withQuotedGtClosed);

    const withLowercaseHtml = '<button>plain html';
    expect(markOpenComponents(withLowercaseHtml, ['Button'])).toBe(withLowercaseHtml);

    const withRealOpen = 'Hello <Button label="a > b">still streaming';
    expect(markOpenComponents(withRealOpen, ['Button'])).toBe(
      'Hello <Button data-building="true" label="a > b">still streaming'
    );
  });
});

