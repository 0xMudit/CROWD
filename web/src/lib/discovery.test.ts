import { expect, it } from 'vitest';
import { createDiscovery } from '../../../mobile/shared/discovery';

const art = { id: '1', category: 'art', status: 'active', starting_price_paise: 50000, end_at: '2030-01-01T00:00:00Z' };
const guitar = { ...art, id: '2', category: 'music' };
const piano = { ...guitar, id: '3', starting_price_paise: 900000 };
const page = [art, guitar, piano];

it('requires consent, learns from a view only once and resets without changing grid order', () => {
  const model = createDiscovery();
  model.learn(guitar, 'save');
  expect(model.pick(page, 0)?.item).toBe(art);
  model.reset(true);
  model.learn(guitar, 'view');
  const first = model.snapshot();
  model.learn(guitar, 'view');
  expect(model.snapshot()).toBe(first);
  expect(model.pick(page, 0)?.item).toBe(piano);
  model.learn(piano, 'less');
  expect(model.pick(page, 0)?.item).toBe(art);
  model.reset();
  expect(model.enabled()).toBe(false);
  expect(model.pick([piano], 0)?.item).toBe(piano);
  expect(page.map(item => item.id)).toEqual(['1', '2', '3']);
});

it('respects dismissals, closed auctions and expiry even after a successful bid', () => {
  const model = createDiscovery();
  model.reset(true);
  model.learn(guitar, 'bid');
  expect(model.pick(page, 0)?.reason).toBe('More in music');
  model.learn(piano, 'less');
  expect(model.pick([piano, { ...art, status: 'closed' }], 0)).toBeUndefined();
  expect(model.pick(page, Date.parse(art.end_at))).toBeUndefined();
});
