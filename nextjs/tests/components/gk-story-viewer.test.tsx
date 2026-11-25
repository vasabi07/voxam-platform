import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { GKStoryViewer, GKNugget } from '@/components/clat/GKStoryViewer'

let nextId = 0
function nugget(over: Partial<GKNugget>): GKNugget {
  return {
    block_id: `b${nextId++}`,
    title: 'T',
    category: 'National Affairs',
    content: '',
    key_facts: [],
    why_clat_relevant: 'because',
    nugget_type: 'current_affairs',
    source_urls: [],
    card_url: '/gk-cards/2026-11-24/post_01.png',
    questions: [],
    ...over,
  }
}

// Letter-style: options carry "A. " prefixes and correct_answer is just "B".
const letterQuiz = {
  question_id: 'q1',
  text: 'Which principle?',
  options: ['A. Federalism', 'B. Judicial neutrality', 'C. Secularism', 'D. Direct democracy'],
  correct_answer: 'B',
  bloom_level: 'understand',
  difficulty: 'easy',
}
// Text-style: plain options and correct_answer is the option text.
const textQuiz = {
  question_id: 'q2',
  text: 'Why was it cancelled?',
  options: ['Glitch', 'Administrative reasons', 'Few applicants', 'Injunction'],
  correct_answer: 'Administrative reasons',
  bloom_level: 'remember',
  difficulty: 'easy',
}

function firstBarWidth(container: HTMLElement): string {
  const fill = container.querySelector('div.h-\\[3px\\] > div') as HTMLElement
  return fill.style.width
}

function renderViewer(nuggets: GKNugget[]) {
  return render(<GKStoryViewer nuggets={nuggets} date="2026-11-24" apiUrl="http://localhost:8000" />)
}

describe('GKStoryViewer progress bar', () => {
  it('goes card 50% -> quiz 100% and stays at 100% after answering (never moves back)', () => {
    const { container } = renderViewer([nugget({ questions: [letterQuiz] }), nugget({ block_id: 'b2' })])
    expect(firstBarWidth(container)).toBe('50%')

    fireEvent.keyDown(window, { key: 'ArrowRight' }) // card -> quiz
    expect(firstBarWidth(container)).toBe('100%')

    fireEvent.click(screen.getByText('Federalism')) // wrong answer
    expect(firstBarWidth(container)).toBe('100%')
  })

  it('a story without a quiz is a single full segment', () => {
    const { container } = renderViewer([nugget({}), nugget({ block_id: 'b2' })])
    expect(firstBarWidth(container)).toBe('100%')
  })
})

describe('GKStoryViewer quiz answers', () => {
  it('marks the right option correct when correct_answer is a letter, and shows CORRECT!', () => {
    renderViewer([nugget({ questions: [letterQuiz] })])
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.click(screen.getByText('Judicial neutrality'))
    expect(screen.getByText('CORRECT!')).toBeTruthy()
    expect(screen.queryByText('✗')).toBeNull()
  })

  it('names the right answer (letter + text) after a wrong pick on a letter-style question', () => {
    renderViewer([nugget({ questions: [letterQuiz] })])
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.click(screen.getByText('Secularism'))
    expect(screen.getByText('ANSWER: B. Judicial neutrality')).toBeTruthy()
    expect(screen.getByText('✗')).toBeTruthy()
  })

  it('does not print the letter twice ("A  A. Federalism")', () => {
    renderViewer([nugget({ questions: [letterQuiz] })])
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    expect(screen.queryByText('A. Federalism')).toBeNull()
    expect(screen.getByText('Federalism')).toBeTruthy()
  })

  it('still works when correct_answer is the option text', () => {
    renderViewer([nugget({ questions: [textQuiz] })])
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.click(screen.getByText('Administrative reasons'))
    expect(screen.getByText('CORRECT!')).toBeTruthy()
  })
})

describe('GKStoryViewer stage', () => {
  const three = () => [
    nugget({ title: 'First', questions: [letterQuiz] }),
    nugget({ title: 'Second', questions: [textQuiz] }),
    nugget({ title: 'Third' }),
  ]

  it('shows the active card with the next cards peeking on the right', () => {
    renderViewer(three())
    expect(screen.getByTestId('stage-card-0').getAttribute('data-offset')).toBe('0')
    expect(screen.getByTestId('stage-card-1').getAttribute('data-offset')).toBe('1')
    expect(screen.getByTestId('stage-card-2').getAttribute('data-offset')).toBe('2')
    expect(screen.queryByTestId('stage-card--1')).toBeNull()
  })

  it('shows the previous card on the left once you move on', () => {
    renderViewer(three())
    fireEvent.keyDown(window, { key: 'ArrowRight' }) // card -> quiz
    fireEvent.click(screen.getByText('Judicial neutrality'))
    fireEvent.keyDown(window, { key: 'ArrowRight' }) // -> story 2
    expect(screen.getByTestId('stage-card-0').getAttribute('data-offset')).toBe('-1')
    expect(screen.getByTestId('stage-card-1').getAttribute('data-offset')).toBe('0')
    // the new active story starts on its card, not on a leftover quiz
    expect(screen.queryByText('QUICK QUIZ')).toBeNull()
  })

  it('clicking a peeking card jumps to it', () => {
    const { container } = renderViewer(three())
    fireEvent.click(screen.getByTestId('stage-card-1'))
    expect(screen.getByTestId('stage-card-1').getAttribute('data-offset')).toBe('0')
    expect(screen.getByTestId('stage-card-0').getAttribute('data-offset')).toBe('-1')
    expect(firstBarWidth(container)).toBe('100%') // first segment is now complete
  })

  it('only the active card carries the quiz; neighbours stay as card images', () => {
    renderViewer(three())
    fireEvent.keyDown(window, { key: 'ArrowRight' }) // story 1 -> quiz
    expect(screen.getAllByText('QUICK QUIZ')).toHaveLength(1)
    expect(screen.queryByText('Why was it cancelled?')).toBeNull() // story 2's quiz is not shown
  })
})
