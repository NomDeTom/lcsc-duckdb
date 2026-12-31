import { blank, libraries, operators, presets, sorts, type Rule, type Search } from './model.ts'

export function rangePath(lo: number, hi: number) {
  return `/search?preset=current-sense&lo=${lo}&hi=${hi}`
}

// A whole search in the address: ?category=…&sub=…&rule=attr:op:value, with ".." between the two
// ends of a range and "|" between the choices of "in".
function linked(params: URLSearchParams): Search {
  const get = (key: string) => params.get(key)?.trim() ?? ''
  const rules = params.getAll('rule').flatMap((text): Rule[] => {
    const [, attr, op, value] = /^([^:]+):([^:]+):(.+)$/.exec(text) ?? []
    if (!Object.hasOwn(operators, op ?? '')) return []
    const split = op === 'in' ? '|' : op === 'covers' || op === 'within' ? '..' : null
    return [{ attr, op: op as Rule['op'], values: split ? value.split(split) : [value] }]
  })
  const library = get('library'),
    sort = get('sort'),
    qty = Number(get('qty'))
  return {
    ...blank,
    category: get('category'),
    sub: get('sub'),
    query: get('q'),
    pkg: get('pkg'),
    rules,
    library: Object.hasOwn(libraries, library) ? (library as Search['library']) : 'all',
    sort: Object.hasOwn(sorts, sort) ? (sort as Search['sort']) : 'stock_desc',
    qty: qty === 10 || qty === 100 || qty === 1000 ? qty : 1,
  }
}

// null means overview. An unspecified search lets the catalog choose its default.
export function route(url: URL): { search?: Search } | null {
  const [hash, query] = url.hash.split('?')
  const params = new URLSearchParams(url.search)
  new URLSearchParams(query).forEach((value, key) =>
    key === 'rule' ? params.append(key, value) : params.set(key, value),
  )
  if (params.get('category')) return { search: linked(params) }
  const term = (params.get('q') ?? params.get('query'))?.trim()
  if (term) return { search: { ...blank, query: term } }
  const key = params.get('preset')
  const preset = presets.find((p) => p.key === key)
  if (preset) {
    const { search } = preset
    const lo = Number(params.get('lo')),
      hi = Number(params.get('hi'))
    if (
      key === 'current-sense' &&
      params.get('lo') &&
      params.get('hi') &&
      Number.isFinite(lo) &&
      Number.isFinite(hi) &&
      lo < hi
    ) {
      const [voltage, bandwidth] = search.rules
      return {
        search: {
          ...search,
          sort: 'price_asc',
          rules: [{ ...voltage, values: [lo + 'V', hi + 'V'] }, bandwidth],
        },
      }
    }
    return { search }
  }
  return /^\/(app|search)\/?$/.test(url.pathname) || /^#\/?(workbench|search)\/?$/.test(hash)
    ? {}
    : null
}

export function navigate(path: string) {
  history.pushState(null, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
  window.scrollTo(0, 0)
}
