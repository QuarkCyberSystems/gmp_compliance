/**
 * User-manual screenshot robot.
 *
 * Logs into the Desk as a dedicated read-only user and captures the screens
 * referenced by docs/USER_MANUAL.md into docs/images/. Re-run after UI changes
 * so the manual never goes stale.
 *
 * Usage:
 *   NODE_PATH=<dir containing playwright> \
 *   SHOT_PASS=<password> [SHOT_USER=screenshots@quarkcs.com] \
 *   [SHOT_BASE=http://medochemie.quarkcyber.systems] [SHOT_ONLY=name1,name2] \
 *   node capture.js
 *
 * The robot only VIEWS pages — it never submits documents or workflow actions.
 */
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = (process.env.SHOT_BASE || 'http://medochemie.quarkcyber.systems').replace(/\/$/, '');
const USER = process.env.SHOT_USER || 'screenshots@quarkcs.com';
const PASS = process.env.SHOT_PASS;
const OUT = path.resolve(__dirname, '..', 'images');

// Exemplar records (live data, 2026-07-16). Update when records disappear.
const R = {
  itemApi: '41100103',              // TRAZODONE PIRAMAL (API)
  itemGroup: 'API',
  manufacturer: 'M00035',           // Laboratorios Espinos y Bofill S.A LEBSA
  chain: 'MC00059',
  ssl: 'SSL000017',                 // Approved Supplier Status
  po: 'PUR-ORD-2026-00024',         // Approved PO
  pr: 'PR26000008',                 // Submitted Purchase Receipt
  batch: '26074003',                // Batch with status-dimension ledger activity
  isc: 'ISC2600407',                // Submitted Inventory Status Change (Released)
  bom: 'BOM-21200001-004',          // Released trazodone tablets BOM
  wo: 'WO-26-00410',                // In Process Work Order
  woWeigh: 'WO-26-00380',           // WO with active weighing-room reservations
  lbl: 'LBL-00437',                 // Label Print Ledger record
  pick: 'STO-PICK-2026-00018',      // Completed Pick List
};

// One entry per screenshot. `wait` = selector proving the screen rendered,
// `pause` = extra settle time (dashboards fire async calls), `scroll` = bring a
// section into view first, `action` = interaction before shooting.
const SHOTS = [
  { name: '01-gmp-workspace', route: '/app/gmp-compliance', wait: '.layout-main', pause: 4500 },
  { name: '02-item-group', route: `/app/item-group/${R.itemGroup}`, wait: '.form-page', pause: 2500 },
  { name: '03-item', route: `/app/item/${R.itemApi}`, wait: '.form-page', pause: 3000 },
  { name: '04-warehouse-tree', route: '/app/warehouse/view/tree', wait: '.tree', pause: 3000 },
  { name: '05-manufacturer', route: `/app/manufacturer/${R.manufacturer}`, wait: '.form-page', pause: 2500 },
  { name: '06-manufacturer-chain', route: `/app/manufacturer-chain/${R.chain}`, wait: '.form-page', pause: 2500 },
  { name: '07-supplier-status', route: `/app/supplier-status/${R.ssl}`, wait: '.form-page', pause: 2500 },
  { name: '08-purchase-order', route: `/app/purchase-order/${R.po}`, wait: '.form-page', pause: 2500 },
  { name: '09-purchase-receipt', route: `/app/purchase-receipt/${R.pr}`, wait: '.form-page', pause: 2500 },
  { name: '09b-purchase-receipt-containers', route: `/app/purchase-receipt/${R.pr}`, wait: '.form-page', pause: 2500,
    scroll: 'custom_received_containers' },
  { name: '10-batch', route: `/app/batch/${R.batch}`, wait: '.form-page', pause: 4000 },
  { name: '11-isc', route: `/app/inventory-status-change/${R.isc}`, wait: '.form-page', pause: 3000 },
  { name: '11b-isc-grid', route: `/app/inventory-status-change/${R.isc}`, wait: '.form-page', pause: 3000,
    scroll: 'table_tixd' },
  { name: '12-istr-list', route: '/app/inventory-status-transition-rule', wait: '.list-row', pause: 2500 },
  { name: '13-bom', route: `/app/bom/${R.bom}`, wait: '.form-page', pause: 3000 },
  { name: '13b-bom-items', route: `/app/bom/${R.bom}`, wait: '.form-page', pause: 3000,
    scroll: 'items' },
  { name: '14-work-order', route: `/app/work-order/${R.wo}`, wait: '.form-page', pause: 3000 },
  { name: '14b-wo-required-items', route: `/app/work-order/${R.wo}`, wait: '.form-page', pause: 3000,
    scroll: 'required_items' },
  { name: '15-dispensing-queue', route: '/app/dispensing-queue', wait: '.dq-row', pause: 4000 },
  { name: '16-dispensing-queue-detail', route: '/app/dispensing-queue', wait: '.dq-row', pause: 3000,
    action: async (page) => {
      const row = page.locator(`.dq-row[data-wo="${R.woWeigh}"]`);
      await ((await row.count()) ? row.first() : page.locator('.dq-row').first()).click();
      await page.waitForTimeout(3500);
    } },
  { name: '17-weighing-console', route: `/app/dispensing-queue?view=weigh&wo=${R.woWeigh}`, wait: '.dq-row', pause: 7000 },
  { name: '18-label-ledger-list', route: '/app/label-print-ledger', wait: '.list-row', pause: 2500 },
  { name: '19-label-ledger-record', route: `/app/label-print-ledger/${R.lbl}`, wait: '.form-page', pause: 2500 },
  { name: '20-signature-log', route: '/app/signature-log', wait: '.list-row', pause: 2500 },
  { name: '21-pick-list', route: `/app/pick-list/${R.pick}`, wait: '.form-page', pause: 2500 },
  { name: '22-report-inventory-status-balance', route: '/app/query-report/Inventory%20Status%20Balance', wait: '.datatable', pause: 5000 },
  { name: '23-report-isc', route: '/app/query-report/Inventory%20Status%20Change%20Report', wait: '.datatable', pause: 5000 },
  { name: '24-report-reduced-testing', route: '/app/query-report/Reduced%20Testing', wait: '.datatable', pause: 5000 },
  { name: '25-report-wo-stock-demand', route: '/app/query-report/Work%20Order%20Stock%20Demand', wait: '.datatable', pause: 6000 },
  { name: '26-medo-settings', route: '/app/medo-settings', wait: '.form-page', pause: 3000 },
  { name: '27-report-weighing', route: '/app/query-report/Weighing%20Report?company=MEDOCHEMIE&from_date=2026-06-16&to_date=2026-07-16', wait: '.datatable', pause: 5000 },
];

(async () => {
  if (!PASS) {
    console.error('SHOT_PASS env var is required');
    process.exit(1);
  }
  fs.mkdirSync(OUT, { recursive: true });

  const only = process.env.SHOT_ONLY ? process.env.SHOT_ONLY.split(',') : null;
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 2,
    colorScheme: 'light',
  });

  // --- login ---
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' });
  if (!page.url().includes('/app')) {
    await page.fill('#login_email', USER);
    await page.fill('#login_password', PASS);
    await page.click('.btn-login');
    await page.waitForURL('**/app**', { timeout: 30000 });
  }
  console.log('logged in as', USER);

  let failed = 0;
  for (const shot of SHOTS) {
    if (only && !only.includes(shot.name)) continue;
    try {
      await page.goto(BASE + shot.route, { waitUntil: 'domcontentloaded' });
      await page.waitForSelector(shot.wait, { timeout: 30000 }).catch(() =>
        console.warn(`  (wait selector missed on ${shot.name} — shooting anyway)`));
      await page.waitForTimeout(shot.pause || 2500);
      await page.keyboard.press('Escape'); // dismiss stray onboarding/update dialogs
      if (shot.scroll) {
        // Frappe-native: switches to the right form tab and scrolls the field into view.
        await page.evaluate((fieldname) => {
          if (window.cur_frm && window.cur_frm.scroll_to_field) window.cur_frm.scroll_to_field(fieldname);
        }, shot.scroll);
        await page.waitForTimeout(1200);
      }
      if (shot.action) await shot.action(page);
      await page.screenshot({ path: path.join(OUT, `${shot.name}.png`) });
      console.log('captured', shot.name);
    } catch (e) {
      failed++;
      console.error('FAILED', shot.name, '-', e.message.split('\n')[0]);
    }
  }

  await browser.close();
  console.log(failed ? `${failed} shot(s) failed` : 'all shots captured');
  process.exit(failed ? 1 : 0);
})();
