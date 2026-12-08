/**
 * Real Live-Browser Playwright E2E UI Test Runner for Refast.
 *
 * Usage:
 *   node tests/e2e/run_playwright_ui_tests.mjs <base_url>
 *
 * Resolves `playwright` from `src/refast-client/node_modules/playwright` via
 * `createRequire` and launches headless Chrome (with fallback to Edge / Chromium).
 */

import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const clientPkgPath = path.resolve(__dirname, '../../src/refast-client/package.json');
const requireFromClient = createRequire(clientPkgPath);
const { chromium } = requireFromClient('playwright');

const baseUrl = (process.argv[2] || '').replace(/\/+$/, '');
if (!baseUrl) {
  console.error('Usage: node tests/e2e/run_playwright_ui_tests.mjs <base_url>');
  process.exit(2);
}

function assert(condition, message) {
  if (!condition) {
    throw new Error(`Assertion failed: ${message}`);
  }
}

async function launchBrowser() {
  const attempts = [
    { label: 'chrome', options: { headless: true, channel: 'chrome' } },
    { label: 'msedge', options: { headless: true, channel: 'msedge' } },
    { label: 'bundled-chromium', options: { headless: true } },
  ];

  const errors = [];
  for (const attempt of attempts) {
    try {
      const browser = await chromium.launch(attempt.options);
      console.log(`[INFO] Launched headless browser via channel=${attempt.label}`);
      return browser;
    } catch (err) {
      errors.push(`${attempt.label}: ${err?.message || err}`);
    }
  }
  throw new Error(`Failed to launch Chromium browser:\n${errors.join('\n')}`);
}

async function attachTelemetry(page) {
  const state = {
    pageErrors: [],
    consoleErrors: [],
    wsConnected: false,
    wsUrls: [],
  };

  await page.addInitScript(() => {
    window.__refastCspViolations = [];
    document.addEventListener('securitypolicyviolation', (event) => {
      window.__refastCspViolations.push({
        effectiveDirective: event.effectiveDirective,
        violatedDirective: event.violatedDirective,
        blockedURI: event.blockedURI,
        sourceFile: event.sourceFile,
        lineNumber: event.lineNumber,
        columnNumber: event.columnNumber,
        disposition: event.disposition,
        sample: event.sample || '',
      });
    });
  });

  page.on('pageerror', (err) => {
    state.pageErrors.push({
      message: err.message,
      stack: err.stack || '',
    });
  });

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      state.consoleErrors.push(msg.text());
    }
  });

  page.on('websocket', (ws) => {
    state.wsConnected = true;
    state.wsUrls.push(ws.url());
  });

  return state;
}

async function getCspViolations(page) {
  return page.evaluate(() => Array.isArray(window.__refastCspViolations) ? window.__refastCspViolations : []);
}

async function waitForRefastReady(page, rootSelector = '#e2e-root') {
  // Wait for loading overlay to be removed or hidden, and root component to render
  await page.waitForFunction(
    () => {
      const overlay = document.getElementById('refast-loading-overlay');
      if (!overlay) return true;
      const style = window.getComputedStyle(overlay);
      return style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0';
    },
    { timeout: 15000 }
  );
  await page.waitForSelector(rootSelector, { state: 'visible', timeout: 15000 });
}

async function runTests() {
  const browser = await launchBrowser();
  const failures = [];
  let passedCount = 0;

  async function runScenario(name, fn) {
    try {
      await fn();
      passedCount += 1;
      console.log(`[PASS] ${name}`);
    } catch (err) {
      failures.push({ name, error: err?.stack || err?.message || String(err) });
      console.error(`[FAIL] ${name}\n${err?.stack || err?.message || err}`);
    }
  }

  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    const telemetry = await attachTelemetry(page);

    let initialCspHeader = '';

    // ------------------------------------------------------------------
    // Scenario 1: Strict Nonce CSP Boot & Zero Runtime Violations
    // ------------------------------------------------------------------
    await runScenario('1. Strict Nonce CSP Boot & Zero Runtime Violations', async () => {
      const response = await page.goto(`${baseUrl}/`, { waitUntil: 'domcontentloaded' });
      assert(response && response.status() === 200, `Expected HTTP 200 on /, got ${response?.status()}`);

      initialCspHeader = response.headers()['content-security-policy'] || '';
      console.log(`[INFO] Content-Security-Policy: ${initialCspHeader}`);
      assert(initialCspHeader.includes("'nonce-"), `Expected nonce CSP header, got: ${initialCspHeader}`);
      assert(!initialCspHeader.includes("'unsafe-eval'"), `Unexpected unsafe-eval in CSP: ${initialCspHeader}`);

      await waitForRefastReady(page, '#e2e-root');
      // Give WebSocket & initial effects a brief moment to settle
      await page.waitForTimeout(300);

      assert(telemetry.wsConnected, 'Expected live WebSocket connection to Refast server');
      console.log(`[INFO] Connected WebSockets: ${telemetry.wsUrls.join(', ')}`);

      const headingText = await page.locator('#page-heading').textContent();
      assert(
        headingText && headingText.includes('Refast Live E2E Suite'),
        `Unexpected heading text: ${headingText}`
      );

      const cspViolations = await getCspViolations(page);
      if (cspViolations.length > 0) {
        console.error('[CSP VIOLATIONS DETECTED]', JSON.stringify(cspViolations, null, 2));
      }
      if (telemetry.pageErrors.length > 0) {
        console.error('[PAGE ERRORS DETECTED]', JSON.stringify(telemetry.pageErrors, null, 2));
      }
      if (telemetry.consoleErrors.length > 0) {
        console.error('[CONSOLE ERRORS DETECTED]', JSON.stringify(telemetry.consoleErrors, null, 2));
      }

      assert(
        telemetry.pageErrors.length === 0,
        `Uncaught pageerrors on boot: ${JSON.stringify(telemetry.pageErrors)}`
      );
      assert(
        cspViolations.length === 0,
        `CSP violations on boot: ${JSON.stringify(cspViolations)}`
      );
    });

    // ------------------------------------------------------------------
    // Scenario 2: Live Interactive Counter Callback + Server-Pinned bound_args
    // ------------------------------------------------------------------
    await runScenario('2. Live Interactive Counter Callback + Server-Pinned bound_args', async () => {
      const counter = page.locator('#counter-value');
      const incBtn = page.locator('#inc-btn');

      assert((await counter.textContent())?.trim() === 'Count: 0', `Initial counter was ${await counter.textContent()}`);

      await incBtn.click();
      await page.waitForFunction(
        () => document.getElementById('counter-value')?.textContent?.trim() === 'Count: 5',
        { timeout: 10000 }
      );

      await incBtn.click();
      await page.waitForFunction(
        () => document.getElementById('counter-value')?.textContent?.trim() === 'Count: 10',
        { timeout: 10000 }
      );

      assert(
        (await counter.textContent())?.trim() === 'Count: 10',
        `Expected Count: 10 after two clicks, got ${await counter.textContent()}`
      );
    });

    // ------------------------------------------------------------------
    // Scenario 3: Live Browser XSS Defense (Markdown + Iframe)
    // ------------------------------------------------------------------
    await runScenario('3. Live Browser XSS Defense (Markdown + Iframe)', async () => {
      const xssVal = await page.evaluate(() => window.__refastXss);
      assert(xssVal === undefined, `XSS payload executed! window.__refastXss = ${xssVal}`);

      const mdScriptCount = await page.locator('#xss-markdown script').count();
      assert(mdScriptCount === 0, `Expected 0 <script> elements inside #xss-markdown, found ${mdScriptCount}`);

      const mdSvgOnloadCount = await page.locator('#xss-markdown svg[onload]').count();
      assert(mdSvgOnloadCount === 0, `Expected 0 <svg onload> elements inside #xss-markdown, found ${mdSvgOnloadCount}`);

      const mdIframeCount = await page.locator('#xss-markdown iframe').count();
      assert(mdIframeCount === 0, `Expected 0 <iframe> elements inside #xss-markdown, found ${mdIframeCount}`);

      const mdText = (await page.locator('#xss-markdown').textContent()) || '';
      assert(mdText.includes('Hello'), `Expected Markdown to still render safe text 'Hello', got: ${mdText}`);

      const iframe = page.locator('#test-iframe');
      await iframe.waitFor({ state: 'attached', timeout: 5000 });
      const sandboxAttr = (await iframe.getAttribute('sandbox')) || '';
      const tokens = sandboxAttr.trim().split(/\s+/).filter(Boolean);
      assert(
        tokens.includes('allow-scripts'),
        `Expected #test-iframe sandbox to include 'allow-scripts', got: ${JSON.stringify(sandboxAttr)}`
      );
      assert(
        !tokens.includes('allow-same-origin'),
        `Expected #test-iframe sandbox NOT to include 'allow-same-origin', got: ${JSON.stringify(sandboxAttr)}`
      );

      // Re-verify XSS global stayed undefined after iframe attachment
      await page.waitForTimeout(200);
      const xssValAfter = await page.evaluate(() => window.__refastXss);
      assert(xssValAfter === undefined, `XSS executed via iframe! window.__refastXss = ${xssValAfter}`);
    });

    // ------------------------------------------------------------------
    // Scenario 4: Interactive Components in Real DOM
    // ------------------------------------------------------------------
    await runScenario('4a. Interactive Components — Tabs click + ArrowRight/ArrowLeft', async () => {
      const tabs = page.locator('#demo-tabs');
      const tab1 = tabs.locator('[role="tab"]', { hasText: 'Overview' });
      const tab2 = tabs.locator('[role="tab"]', { hasText: 'Details' });
      const tab3 = tabs.locator('[role="tab"]', { hasText: 'Settings' });

      assert((await tab1.getAttribute('aria-selected')) === 'true', 'Tab 1 should be initially selected');
      await page.locator('#panel-tab1').waitFor({ state: 'visible', timeout: 5000 });

      // Click second tab
      await tab2.click();
      assert((await tab2.getAttribute('aria-selected')) === 'true', 'Tab 2 should be selected after click');
      await page.locator('#panel-tab2').waitFor({ state: 'visible', timeout: 5000 });

      // Press ArrowRight -> should switch to Tab 3
      await tab2.focus();
      await page.keyboard.press('ArrowRight');
      assert((await tab3.getAttribute('aria-selected')) === 'true', 'Tab 3 should be selected after ArrowRight');
      await page.locator('#panel-tab3').waitFor({ state: 'visible', timeout: 5000 });

      // Press ArrowLeft -> should switch back to Tab 2
      await page.keyboard.press('ArrowLeft');
      assert((await tab2.getAttribute('aria-selected')) === 'true', 'Tab 2 should be selected after ArrowLeft');
      await page.locator('#panel-tab2').waitFor({ state: 'visible', timeout: 5000 });
    });

    await runScenario('4b. Interactive Components — DataTable numeric sorting', async () => {
      const table = page.locator('#demo-table');
      const scoreHeaderBtn = table.locator('thead th button', { hasText: 'Score' });
      await scoreHeaderBtn.click();

      const scores = await table.locator('tbody tr td:nth-child(2)').allTextContents();
      const trimmedScores = scores.map((s) => s.trim());
      assert(
        JSON.stringify(trimmedScores) === JSON.stringify(['2', '10', '20', '100']),
        `Expected numeric ascending order ['2','10','20','100'], got ${JSON.stringify(trimmedScores)}`
      );
    });

    await runScenario('4c. Interactive Components — Dialog open & content rendering', async () => {
      await page.locator('#open-dialog-btn').click();
      const dialog = page.locator('[role="dialog"]');
      await dialog.waitFor({ state: 'visible', timeout: 5000 });

      const dialogText = (await dialog.textContent()) || '';
      assert(dialogText.includes('Edit Profile'), `Expected dialog title 'Edit Profile', got: ${dialogText}`);
      assert(
        dialogText.includes('Edit Profile Body Content'),
        `Expected dialog body content, got: ${dialogText}`
      );

      // Close dialog so subsequent keyboard tests interact cleanly with the page
      await page.keyboard.press('Escape');
      await dialog.waitFor({ state: 'hidden', timeout: 5000 });
    });

    await runScenario('4d. Interactive Components — KeyboardShortcut input guard & global trigger', async () => {
      const input = page.locator('#text-input');
      const statusK = page.locator('#shortcut-k-status');
      const statusA = page.locator('#shortcut-a-status');

      assert((await statusK.textContent())?.trim() === 'Shortcut K count: 0', 'Initial K count should be 0');
      assert((await statusA.textContent())?.trim() === 'Shortcut A count: 0', 'Initial A count should be 0');

      // Focus input and press Control+a and Control+k -> must NOT hijack or trigger shortcuts
      await input.click();
      await page.keyboard.press('Control+a');
      await page.keyboard.press('Control+k');
      await page.waitForTimeout(400);

      assert(
        (await statusA.textContent())?.trim() === 'Shortcut A count: 0',
        `Control+a was hijacked while focused in input! Status: ${await statusA.textContent()}`
      );
      assert(
        (await statusK.textContent())?.trim() === 'Shortcut K count: 0',
        `Control+k was hijacked while focused in input! Status: ${await statusK.textContent()}`
      );

      // Blur input and press Control+k -> MUST fire callback and update DOM
      await input.evaluate((el) => el.blur());
      await page.locator('#page-heading').click();
      await page.keyboard.press('Control+k');

      await page.waitForFunction(
        () => document.getElementById('shortcut-k-status')?.textContent?.trim() === 'Shortcut K count: 1',
        { timeout: 10000 }
      );
      assert(
        (await statusK.textContent())?.trim() === 'Shortcut K count: 1',
        `Expected Shortcut K count: 1 after blur + Control+k, got ${await statusK.textContent()}`
      );
    });

    await runScenario('4e. Interactive Components — ThemeSwitcher toggles html.dark', async () => {
      const switcher = page.locator('#demo-theme-switcher');
      const hadDarkBefore = await page.evaluate(() => document.documentElement.classList.contains('dark'));

      await switcher.click();
      await page.waitForTimeout(150);
      const hasDarkAfterFirst = await page.evaluate(() => document.documentElement.classList.contains('dark'));
      assert(
        hasDarkAfterFirst !== hadDarkBefore,
        `Expected html.dark to toggle on first click (before=${hadDarkBefore}, after=${hasDarkAfterFirst})`
      );

      await switcher.click();
      await page.waitForTimeout(150);
      const hasDarkAfterSecond = await page.evaluate(() => document.documentElement.classList.contains('dark'));
      assert(
        hasDarkAfterSecond === hadDarkBefore,
        `Expected html.dark to toggle back on second click (before=${hadDarkBefore}, after=${hasDarkAfterSecond})`
      );
    });

    // Check zero runtime errors / CSP violations accumulated across all interactive tests on `/`
    await runScenario('4f. Zero PageErrors & Zero CSP Violations Across All Interactive Scenarios', async () => {
      const cspViolations = await getCspViolations(page);
      if (cspViolations.length > 0) {
        console.error('[CSP VIOLATIONS AFTER INTERACTIONS]', JSON.stringify(cspViolations, null, 2));
      }
      if (telemetry.pageErrors.length > 0) {
        console.error('[PAGE ERRORS AFTER INTERACTIONS]', JSON.stringify(telemetry.pageErrors, null, 2));
      }
      assert(
        telemetry.pageErrors.length === 0,
        `Uncaught pageerrors during interactions: ${JSON.stringify(telemetry.pageErrors)}`
      );
      assert(
        cspViolations.length === 0,
        `CSP violations during interactions: ${JSON.stringify(cspViolations)}`
      );
    });

    // ------------------------------------------------------------------
    // Scenario 5: Session Persistence Across HTTP -> WebSocket -> Reload
    // ------------------------------------------------------------------
    await runScenario('5. Session Persistence Across HTTP -> WebSocket -> Reload', async () => {
      // 1. Hit HTTP /login?user=alice to set signed SessionMiddleware cookie in browser context
      const loginResp = await page.goto(`${baseUrl}/login?user=alice`, { waitUntil: 'domcontentloaded' });
      assert(loginResp && loginResp.status() === 200, `Expected HTTP 200 on /login, got ${loginResp?.status()}`);
      const loginBody = await loginResp.json();
      assert(loginBody.ok === true && loginBody.user === 'alice', `Unexpected /login response: ${JSON.stringify(loginBody)}`);

      const cookies = await context.cookies();
      const sessionCookie = cookies.find((c) => c.name === 'refast_session');
      assert(Boolean(sessionCookie), `Expected signed refast_session cookie after /login, got: ${JSON.stringify(cookies)}`);

      // 2. Navigate to /session-page and verify WS reads ctx.session.get("user") === "alice"
      const sessionResp = await page.goto(`${baseUrl}/session-page`, { waitUntil: 'domcontentloaded' });
      assert(sessionResp && sessionResp.status() === 200, `Expected HTTP 200 on /session-page, got ${sessionResp?.status()}`);
      await waitForRefastReady(page, '#session-root');

      const userText = (await page.locator('#session-user').textContent())?.trim();
      assert(
        userText === 'Signed in as: alice',
        `Expected 'Signed in as: alice', got: ${JSON.stringify(userText)}`
      );

      // 3. Click "Save WS Note" button (mutates ctx.session inside WS callback)
      await page.locator('#save-ws-note-btn').click();
      await page.waitForFunction(
        () => document.getElementById('session-note')?.textContent?.trim() === 'Note: from-ws',
        { timeout: 10000 }
      );

      // 4. Full browser reload and verify both user and WS-mutated note persist!
      await page.reload({ waitUntil: 'domcontentloaded' });
      await waitForRefastReady(page, '#session-root');

      const userAfterReload = (await page.locator('#session-user').textContent())?.trim();
      const noteAfterReload = (await page.locator('#session-note').textContent())?.trim();
      assert(
        userAfterReload === 'Signed in as: alice',
        `Expected 'Signed in as: alice' after reload, got: ${JSON.stringify(userAfterReload)}`
      );
      assert(
        noteAfterReload === 'Note: from-ws',
        `Expected 'Note: from-ws' to persist after reload, got: ${JSON.stringify(noteAfterReload)}`
      );

      const cspViolations = await getCspViolations(page);
      assert(
        telemetry.pageErrors.length === 0,
        `Uncaught pageerrors on /session-page: ${JSON.stringify(telemetry.pageErrors)}`
      );
      assert(
        cspViolations.length === 0,
        `CSP violations on /session-page: ${JSON.stringify(cspViolations)}`
      );
    });

    await context.close();
  } finally {
    await browser.close();
  }

  console.log(`\n[SUMMARY] Passed: ${passedCount}, Failed: ${failures.length}`);
  if (failures.length > 0) {
    process.exit(1);
  }
}

runTests().catch((err) => {
  console.error('[FATAL]', err?.stack || err);
  process.exit(1);
});
