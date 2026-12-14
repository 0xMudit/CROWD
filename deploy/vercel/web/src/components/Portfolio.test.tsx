import BidExample from './BidExample'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Portfolio, ScreenTour } from './Portfolio'

afterEach(cleanup)

it('lets a visitor replay a bid without creating a session or submitting a bid', () => {
  const signIn = vi.fn()
  render(<Portfolio signIn={signIn}/>)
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
