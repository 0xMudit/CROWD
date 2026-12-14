import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { ScaleLab } from './ScaleLab'
import { splitLoad } from './scale'

afterEach(cleanup)

it('conserves request counts and keeps all bids off the cache', () => {
  expect(splitLoad(1_000_000,98,95,10)).toEqual({edge:931000,misses:49000,bids:20000,busy:2000,origin:69000})
  for (const reads of [0,1,50,99,100]) for (const hit of [0,30,100]) {
    const r = splitLoad(1_000_000,reads,hit,100)
    expect(r.edge+r.misses+r.bids).toBe(1_000_000)
    expect(r.origin).toBe(r.misses+r.bids)
    expect(r.busy).toBe(r.bids)
  }
})

it('changes hypothetical traffic independently from measured outcomes', () => {
  render(<ScaleLab/>)
  const click = (name: string) => fireEvent.click(screen.getByRole('button',{name}))
  click('Cold cache')
  expect(screen.getByText('1,000,000', {selector: 'strong'})).toBeVisible()
  click('Final minute')
  expect(screen.getByText('120,000')).toBeVisible()
  fireEvent.change(screen.getByRole('slider',{name:'Requests in flight'}),{target:{value:10000}})
  expect(screen.getByText('1,200')).toBeVisible()
  click('P95 wait')
  expect(screen.getByText('43.93 s')).toBeVisible()
  click('Reset traffic model')
  expect(screen.getByText('69,000')).toBeVisible()
  expect(screen.getByText('43.93 s')).toBeVisible()
  click('Alerts stall')
  expect(screen.getByText(/background publisher/)).toBeVisible()
})
