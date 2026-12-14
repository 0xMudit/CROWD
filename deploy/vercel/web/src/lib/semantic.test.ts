import { expect, it } from 'vitest'
import { interpret, rank } from './semantic'
import type { Auction } from './api'

const lot = {id:'a',title:'Mechanical watch', category:'watches', description:'Leather strap',city:'Mumbai',
  status:'active', starting_price_paise:220000, start_at:'2025-01-01', end_at:'2030-01-01'} as Auction
const lots=[lot,{...lot,id:'b',city:'Delhi',current_bid_paise:650000}]
const now=Date.parse('2026-08-01')
it('maps multilingual questions to one shared vector and retains constraints across turns',()=>{
  for(const q of ['मुंबई में घड़ी','ghadi in Mumbai','timepiece Mumbai']){
    const query=interpret(q,lots)
    expect(rank(lots,query,now).map(r=>r.a.id)).toEqual(['a'])
    const all=interpret('anywhere',lots,query)
    expect(rank(lots,all,now)).toHaveLength(2)
    expect(rank(lots,interpret('under ₹2,000',lots,all),now)).toHaveLength(0)
    expect(rank(lots,interpret('watch',lots,query),Date.parse('2031-01-01'))).toHaveLength(0)
  }
})
it('respects current price, unknown terms and active dates',()=>{
  expect(rank(lots,interpret('ghadi 5000 tak',lots),now)).toHaveLength(1)
  expect(rank(lots,interpret('ghadi under 2k',lots),now)).toHaveLength(0)
  expect(rank(lots,interpret('unicorn',lots),now)).toEqual([])
  expect(rank(lots,interpret('watch',lots),Date.parse('2024-01-01'))).toHaveLength(0)
})
