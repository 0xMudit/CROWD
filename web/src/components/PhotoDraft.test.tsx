import { expect, it } from 'vitest'
import { distance, fingerprint } from './PhotoDraft'

it('flags visually similar normalized covers without treating different colors as duplicates',()=>{
  const pixels = (r:number,g:number,b:number)=>new Uint8ClampedArray(Array.from({length:256},()=>[r,g,b,255]).flat())
  const red=fingerprint(pixels(220,20,20))
  expect(red.color).toBe('red')
  expect(distance(red,fingerprint(pixels(215,23,20)))).toBeLessThan(10)
  expect(distance(red,fingerprint(pixels(15,20,210)))).toBeGreaterThan(10)
  expect(()=>fingerprint(new Uint8ClampedArray())).toThrow()
})
