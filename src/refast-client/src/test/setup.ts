import '@testing-library/jest-dom';
import React from 'react';
import { vi } from 'vitest';


// jsdom does not implement ResizeObserver; polyfill it for component tests.
(globalThis as typeof globalThis & { ResizeObserver: unknown }).ResizeObserver = class ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
};

// Mock heavy markdown modules to prevent test timeouts and ESM import cascade
vi.mock('react-markdown', () => {
  return {
    default: ({ children, components }: { children: string; components?: Record<string, React.ComponentType<any>> }) => {
      // Basic mock rendering to support custom tags / images mapping in tests
      const imgMatch = /!\[([^\]]*)\]\(([^)]*)\)/.exec(children);
      if (imgMatch && components?.img) {
        const alt = imgMatch[1];
        const src = imgMatch[2];
        const ImgComp = components.img;
        return React.createElement('div', { 'data-testid': 'mocked-react-markdown' }, 
          React.createElement(ImgComp, { src, alt })
        );
      }

      // Check for HTML-like tag matching to support components mapping in mock
      if (components) {
        for (const tag of Object.keys(components)) {
          const tagRegex = new RegExp(`<(${tag})(?:\\s+([^>]*))?>(.*?)</\\1>|<(${tag})(?:\\s+([^>]*))?\\s*/>|<(${tag})(?:\\s+([^>]*))?\\s*>`, 'i');
          const match = tagRegex.exec(children);
          if (match) {
            const tagName = match[1] || match[4] || match[6];
            const attrsStr = match[2] || match[5] || match[7] || '';
            const innerText = match[3] || '';
            const isUnclosed = !!match[6];

            const tagCompName = Object.keys(components).find(k => k.toLowerCase() === tagName.toLowerCase());
            if (tagCompName) {
              const TagComp = components[tagCompName];
              
              const props: Record<string, any> = {};
              const attrRegex = /([a-zA-Z0-9_-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
              let attrMatch;
              while ((attrMatch = attrRegex.exec(attrsStr)) !== null) {
                const name = attrMatch[1];
                let val: any = attrMatch[2] || attrMatch[3] || attrMatch[4];
                if (val === undefined) val = true;
                props[name] = val;
              }

              if (isUnclosed) {
                props['data-building'] = 'true';
              }

              return React.createElement('div', { 'data-testid': 'mocked-react-markdown' },
                React.createElement(TagComp, props, innerText || children.substring(match.index + match[0].length))
              );
            }
          }
        }
      }

      return React.createElement('div', { 'data-testid': 'mocked-react-markdown' }, children);
    }
  };
});

vi.mock('remark-gfm', () => ({ default: {} }));
vi.mock('rehype-raw', () => ({ default: {} }));
