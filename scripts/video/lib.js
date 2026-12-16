// h0 recorder: Playwright helpers for videos and screenshots of a running app.
//   const V = require(process.env.H0 + '/scripts/video/lib.js')
//   V.config({ out, web: FE, api: BE, chrome: browser.executable, hide: browser.hide_selectors })
// Every pause, shot and finish reads the visible page text; finish() and shot() throw when
// it holds tool or test words (see UNNATURAL), so nothing unnatural reaches a video or image:
// a refused shot writes no file and a refused take is deleted, keeping an earlier take of that name.
const fs = require('fs')
const path = require('path')
const chromium = () => require('playwright').chromium

const cfg = {
  out: process.cwd() + '/',
  web: 'http://localhost:3000',
  api: 'http://localhost:8000',
  viewport: { width: 1440, height: 900 },
  chrome: '/usr/bin/google-chrome',
  hide: [],
  allow: [],
  login: { path: '/login', email: 'input[type=email]', password: 'input[type=password]' },
}

function config(o = {}) {
  Object.assign(cfg, o)
  if (!cfg.out.endsWith('/')) cfg.out += '/'
  fs.mkdirSync(cfg.out + 'raw', { recursive: true })
  return cfg
}

const log = (...a) => console.log('[' + new Date().toISOString().slice(11, 19) + ']', ...a)

const UNNATURAL = [
  [/\bh0\b/i, 'the tool name h0'],
  [/\bproofs?\b/i, 'the word proof'],
  [/\blorem\b/i, 'lorem ipsum'],
  [/\b(foo|asdf|qwerty|xyz)\b/i, 'a placeholder word'],
  [/\b(test|dummy|sample|example|temp|tmp)[ _-]?\d+\b/i, 'a numbered test name'],
  [/\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{10,}\b/i, 'a hex id'],
  [/\b\d{4}-\d{2}-\d{2}-\d{6}\b/, 'a run id'],
]

function unnatural(text, allow = cfg.allow) {
  let t = text
  for (const a of allow) t = t.split(a).join(' ')
  const hits = []
  for (const line of t.split('\n')) {
    for (const [re, why] of UNNATURAL) {
      const m = line.match(re)
      if (m) hits.push({ word: m[0], why, line: line.trim().slice(0, 120) })
    }
  }
  return hits
}

const found = new Map()

async function checkScreen(page, where) {
  let text = ''
  try {
    text = await page.evaluate(() => (document.body ? document.body.innerText : ''))
  } catch (e) {
    return []
  }
  const hits = unnatural(text)
  for (const h of hits) {
    const key = h.word.toLowerCase()
    if (!found.has(key)) found.set(key, { ...h, where })
  }
  return hits
}

function screenProblems() {
  return [...found.values()]
}

function assertNatural(what) {
  const p = screenProblems()
  if (!p.length) return
  const lines = p.map((h) => `  "${h.word}" (${h.why}) at ${h.where}: ${h.line}`)
  throw new Error(`${what}: on screen text does not read like a real person's work:\n${lines.join('\n')}\n` +
    'Rename the data (or pass V.config({ allow: [...] }) for text the product itself shows), then record again.')
}

async function pause(page, ms = 600) {
  await page.waitForTimeout(ms)
  await checkScreen(page, page.url().replace(cfg.web, ''))
}

const CURSOR = `
  window.addEventListener('DOMContentLoaded', () => {
    const c = document.createElement('div');
    c.id = '__fake_cursor';
    c.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24"><path d="M4 2 L4 19 L8.5 14.8 L11.6 21.6 L14.4 20.4 L11.3 13.7 L17.5 13.7 Z" fill="#111" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/></svg>';
    const x = sessionStorage.getItem('__cx') || innerWidth / 2, y = sessionStorage.getItem('__cy') || innerHeight / 2;
    Object.assign(c.style, { position: 'fixed', left: x + 'px', top: y + 'px', width: '22px', height: '22px',
      zIndex: 2147483647, pointerEvents: 'none', transformOrigin: '4px 2px', transition: 'transform .08s',
      filter: 'drop-shadow(0 1px 1px rgba(0,0,0,.3))', marginLeft: '-4px', marginTop: '-2px' });
    document.body.appendChild(c);
    document.addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px';
      sessionStorage.setItem('__cx', e.clientX); sessionStorage.setItem('__cy', e.clientY); }, true);
    document.addEventListener('mousedown', () => { c.style.transform = 'scale(0.85)'; }, true);
    document.addEventListener('mouseup', () => { c.style.transform = 'scale(1)'; }, true);
  });`

const hideScript = (sels) => `
  window.addEventListener('DOMContentLoaded', () => {
    const s = document.createElement('style');
    s.textContent = ${JSON.stringify(sels.map((x) => x + '{display:none !important}').join('\n'))};
    document.head.appendChild(s);
  });`

const pos = { x: 0, y: 0 }

async function glide(page, locator, ms = 450) {
  await locator.waitFor({ state: 'visible' })
  await locator.scrollIntoViewIfNeeded()
  const b = await locator.boundingBox()
  const x = b.x + b.width / 2
  const y = b.y + b.height / 2
  const steps = Math.max(12, Math.round(Math.hypot(x - pos.x, y - pos.y) / 18))
  for (let i = 1; i <= steps; i++) {
    const t = i / steps
    const e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2
    await page.mouse.move(pos.x + (x - pos.x) * e, pos.y + (y - pos.y) * e)
    await page.waitForTimeout(ms / steps)
  }
  pos.x = x
  pos.y = y
}

async function tap(page, locator) {
  await glide(page, locator)
  await page.waitForTimeout(250)
  await page.mouse.down()
  await page.waitForTimeout(90)
  await page.mouse.up()
}

async function type(page, locator, text, delay = 45) {
  await tap(page, locator)
  await page.keyboard.type(text, { delay })
}

async function authState(email, password, file = cfg.out + '.auth-state.json') {
  const browser = await chromium().launch({ executablePath: cfg.chrome, headless: true })
  const ctx = await browser.newContext({ viewport: cfg.viewport })
  const page = await ctx.newPage()
  await page.goto(cfg.web + cfg.login.path, { waitUntil: 'networkidle' })
  await page.fill(cfg.login.email, email)
  await page.fill(cfg.login.password, password)
  await page.press(cfg.login.password, 'Enter')
  await page.waitForURL((u) => !u.pathname.startsWith(cfg.login.path), { timeout: 30000 })
  await page.waitForTimeout(1500)
  await ctx.storageState({ path: file })
  await browser.close()
  return file
}

async function start({ record = true, state, watch, viewport = cfg.viewport, args = [] } = {}) {
  found.clear()
  const browser = await chromium().launch({ executablePath: cfg.chrome, headless: true, args })
  const ctx = await browser.newContext({
    viewport,
    ...(state ? { storageState: state } : {}),
    ...(record ? { recordVideo: { dir: cfg.out + 'raw/', size: viewport } } : {}),
  })
  if (record) await ctx.addInitScript(CURSOR)
  if (cfg.hide.length) await ctx.addInitScript(hideScript(cfg.hide))
  const page = await ctx.newPage()
  pos.x = viewport.width / 2
  pos.y = viewport.height / 2
  const reqs = []
  if (watch) {
    page.on('response', (r) => {
      if (r.url().includes(watch)) {
        reqs.push(`${r.request().method()} ${r.url().replace(cfg.api, '')} -> ${r.status()}`)
      }
    })
  }
  page.on('pageerror', (e) => log('pageerror', e.message))
  return { browser, ctx, page, reqs }
}

async function open(page, where, ms = 1500) {
  await page.goto(where.startsWith('http') ? where : cfg.web + where, { waitUntil: 'networkidle' })
  await page.mouse.move(pos.x, pos.y)
  await pause(page, ms)
}

async function shot(page, name, { file, fullPage = false } = {}) {
  const p = file || cfg.out + 'frames/' + name + '.png'
  const hits = await checkScreen(page, `screenshot ${name}`)
  if (hits.length) assertNatural(`screenshot ${p}`)
  fs.mkdirSync(path.dirname(p), { recursive: true })
  await page.screenshot({ path: p, fullPage })
  log('shot', p)
  return p
}

async function finish({ browser, ctx, page }, name) {
  await checkScreen(page, 'last frame')
  const v = page.video()
  await ctx.close()
  const target = v ? cfg.out + 'raw/' + name + '.webm' : null
  if (v && screenProblems().length) fs.rmSync(await v.path(), { force: true })
  else if (v) {
    fs.renameSync(await v.path(), target)
    log('video', target)
  }
  await browser.close()
  assertNatural(target ? `video ${target}` : name)
  return target
}

module.exports = {
  config, cfg, log, pause, glide, tap, type, authState, start, open, shot, finish,
  checkScreen, screenProblems, unnatural, UNNATURAL,
}
