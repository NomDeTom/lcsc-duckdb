import { useEffect, useState } from 'react'
import type { Part } from './model'

// Favourite parts and project BOMs, shared with presets.html, which shows and edits them.
// "at" is '' in the favourites, and "projectId/" or "projectId/stageId" on a BOM.
const KEY = 'partscope-bom'
const EVENT = 'partscope-bom-change'
export type BomItem = {
  lcsc: string
  at: string
  mfr: string
  maker: string
  package: string
  qty: number
  note: string
  added: string
}
export type Bom = { target: string; items: BomItem[] }

function stored(key: string) {
  try {
    return JSON.parse(localStorage.getItem(key) ?? 'null')
  } catch {
    return null
  }
}
export function readBom(): Bom {
  const b = stored(KEY)
  return { target: String(b?.target ?? ''), items: Array.isArray(b?.items) ? b.items : [] }
}
function write(bom: Bom) {
  try {
    localStorage.setItem(KEY, JSON.stringify(bom))
  } catch {
    alert('This browser wouldn’t save the change.')
  }
  window.dispatchEvent(new Event(EVENT))
}
export function toggled(bom: Bom, part: Part, at: string, today: string): Bom {
  const items = bom.items.filter((i) => i.lcsc !== part.lcsc || i.at !== at)
  if (items.length === bom.items.length)
    items.push({
      lcsc: part.lcsc,
      at,
      mfr: part.mfr_part,
      maker: part.manufacturer,
      package: part.package,
      qty: 1,
      note: '',
      added: today,
    })
  return { ...bom, items }
}

type Project = { id: string; name: string; stages: { id: string; name: string }[] }
export function places(): [string, string][] {
  const projects: Project[] = stored('partscope-presets')?.projects ?? []
  return projects.flatMap((p, i): [string, string][] => [
    [p.id + '/', `${i + 1}.0 ${p.name}`],
    ...p.stages.map((s, j): [string, string] => [`${p.id}/${s.id}`, `${i + 1}.${j + 1} ${s.name}`]),
  ])
}

export function useBom() {
  const [bom, set] = useState(readBom)
  const [options, setOptions] = useState(places)
  // A search opened from a project stage adds to that stage.
  const [asked, ask] = useState(() => new URLSearchParams(location.search).get('for'))
  useEffect(() => {
    const sync = () => {
      set(readBom())
      setOptions(places())
    }
    window.addEventListener(EVENT, sync)
    window.addEventListener('storage', sync)
    return () => {
      window.removeEventListener(EVENT, sync)
      window.removeEventListener('storage', sync)
    }
  }, [])
  const wanted = asked ?? bom.target
  const target = options.some(([id]) => id === wanted) ? wanted : (options[0]?.[0] ?? '')
  const favourites = bom.items.filter((i) => !i.at).length
  return {
    favourites,
    count: bom.items.length - favourites,
    options,
    target,
    choose: (id: string) => {
      ask(id)
      write({ ...readBom(), target: id })
    },
    has: (p: Part, at: string) => bom.items.some((i) => i.lcsc === p.lcsc && i.at === at),
    toggle: (p: Part, at: string) =>
      write(toggled(readBom(), p, at, new Date().toLocaleDateString('en-CA'))),
  }
}
