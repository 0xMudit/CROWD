import Architecture from './Architecture'
import { PictureStory } from './PictureGuide'
import BidExample from './BidExample'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Portfolio, ScreenTour } from './Portfolio'

afterEach(cleanup)

it('lets a visitor replay a bid without creating a session or submitting a bid', () => {
  const signIn = vi.fn()
  render(<Portfolio signIn={signIn}/>)
  fireEvent.click(screen.getByRole('button', { name: 'Bid walkthrough' }))
  const advance = () => fireEvent.click(screen.getByRole('button', { name: 'Next step' }))
  advance()
  expect(screen.getByText('One bid takes the lead')).toBeVisible()
  advance()
  expect(screen.getByText('A retry returns the same bid')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Replay' }))
  expect(screen.getByText('Two buyers bid ₹2,000')).toBeVisible()
  expect(signIn).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Try the demo' }))
  expect(signIn).toHaveBeenCalledOnce()
})

it('links each gallery preview to the full image', () => {
  render(<ScreenTour/>)
  const choices = screen.getAllByRole('button')
  expect(choices).toHaveLength(4)
  const files = ['marketplace', 'seller', 'mobile-browse', 'mobile-auction']
  choices.forEach((choice, i) => {
    fireEvent.click(choice)
    const path = '/screens/' + files[i] + '.jpg'
    expect(choice).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('img')).toHaveAttribute('src', path)
    expect(screen.getByRole('link', { name: /Open full screenshot/ })).toHaveAttribute('href', path)
  })
})

it('separates a stale bid, a replay and a changed request', () => {
  render(<BidExample/>)
  expect(screen.getByText(/Minimum changed/)).toBeVisible()
  fireEvent.click(screen.getByText(/Asha retries/))
  expect(screen.getByText(/Receipt replayed/)).toBeVisible()
  fireEvent.click(screen.getByText(/Asha edits/))
  expect(screen.getByText(/Key already used/)).toBeVisible()
  expect(screen.getByText(/Recorded bids · 1/)).toBeVisible()
})

it('walks through the example without creating a bid and lets a reader start over', () => {
  render(<PictureStory/>)
  expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
  for (const text of ['Who gets the lead?', 'Should she try again?', 'What about Dev?', 'Who wins?']) {
    fireEvent.click(screen.getByRole('button', { name: text }))
  }
  fireEvent.click(screen.getByRole('button', { name: 'Two bids' }))
  expect(screen.getByRole('status')).toHaveTextContent('Look at Asha')
  fireEvent.click(screen.getByRole('button', { name: 'One bid' }))
  expect(screen.getByRole('status')).toHaveTextContent('Exactly')
  fireEvent.click(screen.getByRole('button', { name: 'Read again' }))
  expect(screen.getByText('Did my bid go through?')).toBeVisible()
})

it('supports keyboard buttons, source links and deep links for the system diagram', async () => {
  window.history.replaceState(null, '', '/architecture#search')
  render(<Architecture/>)
  expect(screen.getByText('A buyer looks for a watch')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Next step' }))
  expect(screen.getByText('Each input takes its own path')).toBeVisible()
  expect(screen.getByRole('link', { name: 'View source' })).toHaveAttribute('href', expect.stringContaining('/find.py'))
  fireEvent.click(screen.getByRole('button', { name: 'Bid integrity' }))
  expect(await screen.findByText('A buyer bids ₹2,000')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: /Settlement/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Restart flow' }))
  expect(screen.getByRole('button', { name: 'Previous step' })).toBeDisabled()
  window.history.replaceState(null, '', '/')
})

it('lets visitors explore the campaigns and open the matching experience', () => {
  const signIn = vi.fn()
  render(<Portfolio signIn={signIn}/>)
  const next = screen.getByRole('button', { name: 'Next banner' })
  expect(screen.getByRole('link', { name: 'Architecture' })).toHaveAttribute('href', '/architecture')
  fireEvent.click(next)
  expect(screen.getByRole('link', { name: 'Try selling' })).toHaveAttribute('href', '/account#sell')
  fireEvent.click(next)
  expect(screen.getByRole('link', { name: 'Follow the bid' })).toHaveAttribute('href', '/docs#engineering')
  fireEvent.click(next)
  expect(screen.getByRole('button', { name: 'Try the demo' })).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Previous banner' }))
  expect(screen.getByRole('button', { name: 'Buyer experience' })).toHaveAttribute('aria-pressed','true')
  expect(signIn).not.toHaveBeenCalled()
})
