import test from 'node:test'
import assert from 'node:assert/strict'
import { adjust, covers, initial, samples } from '../src/coverage.ts'
import { presets } from '../src/model.ts'
import { rangePath, route } from '../src/routes.ts'
import { toggled } from '../src/bom.ts'
import { compileRule } from '../src/query.ts'

const resolve = (path: string) => route(new URL(path, 'https://example.test'))

test('overview sections and unrelated parameters stay outside the workbench', () => {
  for (const path of ['/', '/#coverage', '/?utm_source=referral#interfaces'])
    assert.equal(resolve(path), null)
  for (const path of ['/app', '/app/', '/search', '/search/', '/#/search', '/#/workbench'])
    assert.deepEqual(resolve(path), {})
})

test('direct links accept presets, hash queries and encoded MPNs', () => {
  presets.forEach(({ key, search }) => assert.equal(resolve('/?preset=' + key)?.search, search))
  assert.equal(resolve('/#/workbench?q=MAX4172ESA%2BT')?.search?.query, 'MAX4172ESA+T')
  assert.equal(resolve('/#/search?q=C129949')?.search?.query, 'C129949')
  assert.equal(resolve('/app?q=C129949')?.search?.query, 'C129949')
  assert.equal(resolve('/app?preset=current-sense&lo=10&hi=2')?.search, presets[1].search)
})

test('the sample and the compiled search require both limits, inclusive', () => {
  assert.equal(samples.filter((p) => covers(p, initial)).length, 3)
  assert.ok(covers(samples[0], [-4, 80]))
  assert.ok(!covers(samples[3], initial))
  const search = resolve(rangePath(-3, 48))!.search!
  assert.equal(search.sort, 'price_asc')
  assert.equal(compileRule(search.rules[0]).condition, 'val_min <= -3 AND val_max >= 48')
  assert.equal(compileRule(search.rules[1]).condition, 'val_max >= 400000')
})

test('dragging the window preserves width at the stops and cursors cannot cross', () => {
  assert.deepEqual(adjust(initial, 'both', 100), [67, 80])
  assert.deepEqual(adjust(initial, 'both', -100), [-20, -7])
  assert.deepEqual(adjust(initial, 'low', 100), [11, 12])
  assert.deepEqual(adjust(initial, 'high', -100), [-1, 0])
})

test('a whole search can be carried in the address', () => {
  const params = new URLSearchParams({
    category: 'Transistors and Thyristors',
    sub: 'MOSFETs',
    q: '"2 P-Channel"',
    pkg: 'SOT-23-6',
    library: 'basic',
    sort: 'price_asc',
    qty: '10',
  })
  params.append('rule', 'type:in:N-Channel + P-Channel')
  params.append('rule', 'supply_voltage:covers:1.8V..5.5V')
  params.append('rule', 'x:nonsense:1')
  const search = resolve('/search?' + params)?.search
  assert.equal(search?.category, 'Transistors and Thyristors')
  assert.equal(search?.sub, 'MOSFETs')
  assert.equal(search?.query, '"2 P-Channel"')
  assert.equal(search?.library, 'basic')
  assert.equal(search?.sort, 'price_asc')
  assert.equal(search?.qty, 10)
  assert.deepEqual(search?.rules, [
    { attr: 'type', op: 'in', values: ['N-Channel + P-Channel'] },
    { attr: 'supply_voltage', op: 'covers', values: ['1.8V', '5.5V'] },
  ])
  assert.equal(resolve('/#/search?' + params)?.search?.rules.length, 2)
  const odd = resolve('/search?category=Diodes&library=toString&sort=x&qty=7')?.search
  assert.equal(odd?.library, 'all')
  assert.equal(odd?.sort, 'stock_desc')
  assert.equal(odd?.qty, 1)
})

test('a part is kept once per place and adding it again removes it', () => {
  const part = { lcsc: 'C1', mfr_part: 'X', manufacturer: 'Y', package: 'Z' } as never
  const one = toggled({ target: '', items: [] }, part, '', '2026-12-31')
  const two = toggled(one, part, 'p/s', '2026-12-31')
  assert.equal(two.items.length, 2)
  assert.deepEqual(
    toggled(two, part, '', '2026-12-31').items.map((i) => i.at),
    ['p/s'],
  )
})
