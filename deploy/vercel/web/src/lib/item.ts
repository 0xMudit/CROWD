export const itemPath = (id:string) => '/item/'+encodeURIComponent(id)
export const openItem = (id:string) => window.location.assign(itemPath(id))

export function currentItem() {
  const id=location.pathname.match(/^\/item\/([^/]+)\/?$/)?.[1]
  if (id) return id
  if (location.pathname!=='/') return null
  const legacy=new URLSearchParams(location.search).get('auction')
  if (legacy && /^[a-f0-9-]{36}$/i.test(legacy)) {
    history.replaceState(null,'',itemPath(legacy))
    return legacy
  }
  return null
}
