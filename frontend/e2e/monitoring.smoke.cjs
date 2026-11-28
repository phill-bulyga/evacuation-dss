const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium } = require('playwright')
const base = new URL(process.env.MONITORING_E2E_URL ?? 'http://127.0.0.1:4173/')
const output = process.env.MONITORING_E2E_OUTPUT
const admin = process.env.MONITORING_E2E_ADMIN
const reader = process.env.MONITORING_E2E_READER
assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname), 'Use a disposable local database')
const sourceId = 'ui-smoke-' + Date.now()
if (output) fs.mkdirSync(output, { recursive: true })

async function main() {
  const browser = await chromium.launch({headless:true})
  const page = await browser.newPage({viewport:{width:1440,height:1040}, acceptDownloads:true})
  const errors = []
  const external = []
  const frames = []
  page.on('pageerror', error => errors.push(String(error)))
  page.on('request', request => {
    if (new URL(request.url()).origin !== base.origin) external.push(request.url())
  })
  page.on('websocket', socket => {
    if (socket.url().endsWith('/ws/monitoring')) socket.on('framereceived', data => frames.push(data.payload))
  })
  try {
    await page.goto(base.href, {waitUntil:'networkidle'})
    await page.getByText('Групповое решение при чрезвычайной ситуации', {exact:true}).waitFor()
    await page.getByRole('button',{name:'Мониторинг',exact:true}).click()
    if (admin) {
      await page.getByRole('heading', { name: 'Вход в мониторинг' }).waitFor()
      await page.getByLabel(/Ключ доступа/).fill(admin)
      await page.getByRole('button', { name: 'Войти', exact: true }).click()
    }
    await page.getByRole('heading',{name:'Мониторинг ЧС'}).waitFor()
    await page.getByText('Автообновление',{exact:true}).waitFor()
    await page.getByRole('tab',{name:'Сценарии'}).click()
    await page.getByLabel('Длительность, с').fill('6')
    await page.getByLabel('Датчики',{exact:true}).fill('2')
    await page.getByRole('button',{name:'Запустить сценарий'}).click()
    await page.getByRole('button',{name:'Повторить',exact:true}).waitFor({timeout:20000})
    await page.getByRole('button',{name:'Состояния зон',exact:true}).click()
    await page.getByRole('button',{name:'Температура',exact:true}).waitFor()
    await page.getByRole('button',{name:'Температура',exact:true}).click()
    await page.getByRole('heading',{name:'Происхождение значения'}).waitFor()
    assert.equal(await page.getByRole('table').first().getByText('Температура',{exact:true}).count(),1)
    const downloadPromise = page.waitForEvent('download')
    await page.getByRole('button',{name:'CSV',exact:true}).click()
    const downloaded = await downloadPromise
    const csv = fs.readFileSync(await downloaded.path(),'utf8')
    assert.ok(csv.includes('temperature') && csv.includes('raw_ids'))
    await page.getByRole('tab',{name:'Карта',exact:true}).click()
    await page.locator('.monitor-map .leaflet-overlay-pane path').first().waitFor()
    await page.getByText('Зоны · 1',{exact:true}).waitFor()
    await page.getByRole('spinbutton', { name: /Долгота/ }).fill('38.925')
    await page.getByRole('spinbutton', { name: /Широта/ }).fill('47.221')
    await page.getByRole('button', { name: 'Найти наблюдения', exact: true }).click()
    await page.getByText('transport · telemetry-1', { exact: true }).waitFor()
    await page.getByRole('tab',{name:'Обзор',exact:true}).click()
    await page.getByRole('heading',{name:'Карта наблюдений',exact:true}).waitFor()
    await page.getByText('Принято: 15',{exact:true}).waitFor()
    if (output) await page.screenshot({ path: path.join(output, 'desktop.png'), fullPage: true })
    await page.getByRole('tab',{name:'Журнал',exact:true}).click()
    await page.getByLabel('Поиск события').fill('tick')
    await page.getByRole('button',{name:'Найти',exact:true}).click()
    await page.getByRole('button',{name:/tick-/}).first().click()
    await page.getByRole('dialog').getByText('Нормализация и окна',{exact:true}).waitFor()
    await page.getByRole('button',{name:'Закрыть',exact:true}).click()
    await page.getByRole('tab',{name:'Источники',exact:true}).click()
    await page.getByRole('button',{name:'Добавить источник'}).click()
    await page.getByRole('textbox',{name:/Идентификатор/}).fill(sourceId)
    await page.getByRole('textbox',{name:/Название/}).fill('Датчик интерфейса')
    await page.getByRole('button',{name:'Сохранить',exact:true}).click()
    await page.getByText('Датчик интерфейса',{exact:true}).waitFor()
    const field = page.getByRole('combobox',{name:'Набор данных'})
    await field.click()
    await page.getByRole('option',{name:'Рабочие данные',exact:true}).click()
    await page.getByRole('tab',{name:'Журнал',exact:true}).click()
    await page.getByRole('button',{name:'Импорт файла'}).click()
    await page.locator('input[type=file]').setInputFiles({
      name:'ui-smoke.json', mimeType:'application/json', buffer: Buffer.from(JSON.stringify({
        source_id:sourceId, event_id:'ui-import', modality:'sensor', schema_version:'1.0',
        event_time:new Date().toISOString(), measurements:[{parameter:'temperature',unit:'degC',value:28}],
      })),
    })
    await page.getByRole('button',{name:'Импортировать',exact:true}).click()
    await page.getByText(/Принято 1, повторы 0, отклонено 0/).waitFor()
    await page.getByRole('button',{name:'Закрыть',exact:true}).click()
    await page.getByRole('button',{name:'ui-import',exact:true}).waitFor()
    await page.setViewportSize({width:390,height:844})
    await page.getByRole('tab',{name:'Обзор',exact:true}).click()
    await page.getByRole('heading',{name:'Карта наблюдений',exact:true}).waitFor()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth),390)
    if (output) await page.screenshot({ path: path.join(output, 'mobile.png'), fullPage: true })
    if (admin && reader) {
      await page.getByRole('button', { name: 'Выйти', exact: true }).click()
      await page.getByRole('heading', { name: 'Вход в мониторинг' }).waitFor()
      await page.getByLabel(/Ключ доступа/).fill(reader)
      await page.getByRole('button', { name: 'Войти', exact: true }).click()
      await page.getByText('Наблюдатель', { exact: true }).waitFor()
      await page.getByRole('tab', { name: 'Сценарии', exact: true }).click()
      await page.getByRole('heading', { name: 'История запусков', exact: true }).waitFor()
      assert.equal(await page.getByRole('button', { name: 'Запустить сценарий' }).count(), 0)
      await page.getByRole('tab', { name: 'Источники', exact: true }).click()
      await page.getByText('Датчик интерфейса', { exact: true }).waitFor()
      assert.equal(await page.getByRole('button', { name: 'Добавить источник' }).count(), 0)
      assert.equal(await page.evaluate(() => document.cookie.includes('evac_monitoring_session')), false)
    }
    await page.getByRole('button',{name:'Групповые решения',exact:true}).click()
    await page.getByRole('button',{name:/Рассчитать/}).click()
    await page.getByText('Расчёт выполнен и сохранён',{exact:true}).waitFor()
    assert.ok(frames.some(payload => String(payload).includes('refresh')))
    assert.deepEqual(errors,[])
    assert.deepEqual(external,[])
    console.log('Responsive browser: live refresh, scenario, states and CSV, map, history, source, file import and decision calculation passed.')
  } finally { await browser.close() }
}

main().catch(error => { console.error(error); process.exitCode = 1 })
