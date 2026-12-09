/**
 * Lazy KaTeX loader — this file is ONLY ever dynamically imported.
 *
 * Keeping remark-math / rehype-katex / katex in a dedicated module that is
 * never statically imported anywhere ensures the bundler cannot create a
 * static import edge from the main bundle (or vendor chunk) to the katex
 * chunk.  The entire katex dependency tree is fetched only when this module
 * is explicitly imported at runtime.
 *
 * The KaTeX CSS is injected as a <style> side-effect so it is included
 * only when LaTeX rendering is actually needed, and applies any CSP nonce
 * emitted in `<meta name="csp-nonce" content="...">`.
 */
import remarkMathDefault from 'remark-math';
import rehypeKatexDefault from 'rehype-katex';
import katexCss from 'katex/dist/katex.min.css?inline';

export { remarkMathDefault as remarkMath, rehypeKatexDefault as rehypeKatex };

export interface KatexPlugins {
  remarkMath: typeof remarkMathDefault;
  rehypeKatex: typeof rehypeKatexDefault;
}

/**
 * Read the per-request CSP nonce emitted by `render_html_shell` in
 * `<meta name="csp-nonce" content="...">`, if present.
 */
export function getCspNonce(): string | null {
  if (typeof document === 'undefined') return null;
  const meta = document.querySelector('meta[name="csp-nonce"]');
  const nonce = meta?.getAttribute('content')?.trim();
  return nonce ? nonce : null;
}

/**
 * Inject the KaTeX stylesheet into `<head>` once, attaching the page CSP nonce
 * when `<meta name="csp-nonce">` is present.
 */
export function injectKatexStyles(cssText: string = katexCss): HTMLStyleElement | null {
  if (typeof document === 'undefined') return null;
  const existing = document.getElementById('refast-katex-css') as HTMLStyleElement | null;
  if (existing) return existing;

  const style = document.createElement('style');
  style.id = 'refast-katex-css';
  const nonce = getCspNonce();
  if (nonce) {
    style.setAttribute('nonce', nonce);
  }
  style.textContent = cssText;
  document.head.appendChild(style);
  return style;
}

let cachedPluginsPromise: Promise<KatexPlugins> | null = null;

/**
 * Load and cache KaTeX plugins with automatic promise reset on failure so
 * transient network / dynamic-import errors can be retried cleanly.
 */
export function loadKatexPlugins(
  loader: () => Promise<KatexPlugins> = async () => {
    injectKatexStyles();
    return {
      remarkMath: remarkMathDefault,
      rehypeKatex: rehypeKatexDefault,
    };
  },
): Promise<KatexPlugins> {
  if (!cachedPluginsPromise) {
    cachedPluginsPromise = Promise.resolve()
      .then(() => loader())
      .then((plugins) => {
        injectKatexStyles();
        return plugins;
      })
      .catch((error) => {
        // Reset cached promise on error so subsequent calls can retry.
        cachedPluginsPromise = null;
        throw error;
      });
  }
  return cachedPluginsPromise;
}

/**
 * Reset the cached KaTeX loader promise (primarily for testing).
 */
export function resetKatexLoaderCache(): void {
  cachedPluginsPromise = null;
}

// Preserve module-load CSS injection side effect when dynamically imported.
injectKatexStyles();
