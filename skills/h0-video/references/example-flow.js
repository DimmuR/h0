// Example take (delete a notebook): one story in one take, login not
// recorded. Deletes a notebook from its detail page (which lands back on the list), then
// another one from the list's row menu. Seeded before each take, because it deletes.
//
//   scripts/seed.sh && H0=<h0> NODE_PATH=<browser.node_path> node scripts/flow.js
const V = require(process.env.H0 + '/scripts/video/lib.js')
V.config({ out: __dirname + '/..' })

const ROW = '.notebook-list__row:not(.notebook-list__row--head)'
const DEL = '.menu:visible .menu__item--delete'
const row = (page, name) =>
  page.locator(ROW, { has: page.locator('.notebook-list__title', { hasText: name }) })
const names = (page) =>
  page.locator(`${ROW} .notebook-list__title`).allTextContents()
    .then((a) => a.map((s) => s.trim()))

async function confirm(page) {
  await page.waitForSelector('.confirm-dialog:visible')
  await V.pause(page, 1500)
  await V.tap(page, page.locator('.confirm-dialog__actions:visible button', { hasText: 'Delete notebook' }))
  await page.waitForSelector('.confirm-dialog', { state: 'hidden', timeout: 15000 })
}

;(async () => {
  const state = await V.authState('demo@example.test', 'test123!')
  const s = await V.start({ state, watch: '/api/notebooks' })
  const { page } = s
  await V.open(page, '/home')

  await V.tap(page, page.getByText('Notebooks', { exact: true }).first())
  await page.waitForSelector('.notebooks-page', { timeout: 30000 })
  await V.pause(page, 2000)
  await V.tap(page, page.locator('.tabs__tab:visible', { hasText: 'Mine' }).first())
  await page.waitForSelector(ROW, { timeout: 30000 })
  await V.pause(page, 1500)
  V.log('start', await names(page))

  // 1. From the detail page.
  await V.tap(page, row(page, 'Trip to Kraków').locator('.notebook-list__title'))
  await page.waitForSelector('.notebook-details__actions:visible', { timeout: 30000 })
  await V.pause(page, 2500)
  await V.tap(page, page.locator('.notebook-details__actions:visible button').first())
  await V.pause(page, 700)
  await V.tap(page, page.locator(DEL))
  await confirm(page)
  await V.pause(page, 2000)
  V.log('after detail delete', await names(page))

  // 2. From the list's row menu: hover the row first, so the eye follows the cursor.
  const r = row(page, 'Reading list')
  await V.glide(page, r.locator('.notebook-list__title'))
  await V.pause(page, 400)
  await V.tap(page, r.locator('.notebook-list__actions button'))
  await V.pause(page, 700)
  await V.tap(page, page.locator(DEL))
  await confirm(page)
  await V.pause(page, 2500)
  V.log('after list delete', await names(page), s.reqs)
  await V.finish(s, 'delete-notebook')
})().catch((e) => {
  console.error('ERR', e.stack)
  process.exit(1)
})
