import { describe, it, expect } from 'vitest'
import { render } from '@testing-library/react'
import { findSnippetRange, PassageText } from '@/app/exam/_passage-highlight'

// Mock passage that mirrors the actual P01 CLAT passage structure
const MOCK_PASSAGE = `Article 14 of the Constitution of India guarantees to every person equality before the law and equal protection of the laws within the territory of India.

The Supreme Court, in State of West Bengal v Anwar Ali Sarkar (AIR 1952 SC 75), established the 'reasonable classification' test. Under this test, a classification made by the State is permissible if it satisfies two conditions: first, the classification must be based on an intelligible differentia — that is, there must be a distinguishable difference between those grouped together and those left out; second, the differentia must have a rational nexus to the object sought to be achieved by the statute in question.

Rahul, a street food vendor in the city of Devgarh, recently received a notice from the Municipal Corporation.`

describe('findSnippetRange', () => {
  describe('basic matching', () => {
    it('finds an exact substring', () => {
      const range = findSnippetRange(MOCK_PASSAGE, 'intelligible differentia')
      expect(range).not.toBeNull()
      expect(MOCK_PASSAGE.slice(range!.start, range!.end)).toBe('intelligible differentia')
    })

    it('finds a longer phrase across word boundaries', () => {
      const range = findSnippetRange(
        MOCK_PASSAGE,
        'the classification must be based on an intelligible differentia',
      )
      expect(range).not.toBeNull()
      expect(MOCK_PASSAGE.slice(range!.start, range!.end)).toBe(
        'the classification must be based on an intelligible differentia',
      )
    })
  })

  describe('normalization tolerance', () => {
    it('is case-insensitive', () => {
      const range = findSnippetRange(MOCK_PASSAGE, 'INTELLIGIBLE DIFFERENTIA')
      expect(range).not.toBeNull()
      expect(MOCK_PASSAGE.slice(range!.start, range!.end)).toBe('intelligible differentia')
    })

    it('tolerates extra whitespace in the snippet', () => {
      const range = findSnippetRange(MOCK_PASSAGE, '  intelligible    differentia  ')
      expect(range).not.toBeNull()
      expect(MOCK_PASSAGE.slice(range!.start, range!.end)).toBe('intelligible differentia')
    })

    it('tolerates punctuation drift (commas/periods)', () => {
      const range = findSnippetRange(MOCK_PASSAGE, 'intelligible differentia,')
      expect(range).not.toBeNull()
      // Match wraps just the un-normalized passage span; trailing comma
      // belongs to the snippet, not the passage, so it's not in the range.
      expect(MOCK_PASSAGE.slice(range!.start, range!.end)).toBe('intelligible differentia')
    })

    it('matches across an em-dash in the passage', () => {
      // Passage has "intelligible differentia — that is" with an em-dash.
      // Snippet uses a hyphen.
      const range = findSnippetRange(MOCK_PASSAGE, 'intelligible differentia - that is')
      expect(range).not.toBeNull()
    })

    it('matches across a newline in the passage', () => {
      // Snippet spans the end of one paragraph and the start of the next.
      const range = findSnippetRange(
        MOCK_PASSAGE,
        'territory of India. The Supreme Court',
      )
      expect(range).not.toBeNull()
    })

    it('handles a quoted phrase from the passage', () => {
      const range = findSnippetRange(MOCK_PASSAGE, 'reasonable classification')
      expect(range).not.toBeNull()
      // Range wraps the un-normalized passage characters including its quotes.
      const matched = MOCK_PASSAGE.slice(range!.start, range!.end)
      expect(matched.toLowerCase().includes('reasonable classification')).toBe(true)
    })
  })

  describe('non-matches', () => {
    it('returns null when snippet is not in passage', () => {
      expect(findSnippetRange(MOCK_PASSAGE, 'this phrase does not appear')).toBeNull()
    })

    it('returns null when LLM hallucinates a paraphrase', () => {
      // Real example from harness: LLM emitted this paraphrase; passage actually
      // says "both street vendors and restaurants serve food".
      expect(
        findSnippetRange(MOCK_PASSAGE, 'both serve food to the same school-going children'),
      ).toBeNull()
    })

    it('returns null on empty passage', () => {
      expect(findSnippetRange('', 'anything')).toBeNull()
    })

    it('returns null on empty snippet', () => {
      expect(findSnippetRange(MOCK_PASSAGE, '')).toBeNull()
    })

    it('returns null on whitespace-only snippet', () => {
      expect(findSnippetRange(MOCK_PASSAGE, '   ')).toBeNull()
    })

    it('returns null on punctuation-only snippet', () => {
      expect(findSnippetRange(MOCK_PASSAGE, '.,;:')).toBeNull()
    })
  })
})

describe('PassageText', () => {
  it('renders plain passage when no highlight is provided', () => {
    const { container } = render(<PassageText text="hello world" />)
    expect(container.querySelector('mark')).toBeNull()
    expect(container.textContent).toBe('hello world')
  })

  it('renders plain passage when highlight is null', () => {
    const { container } = render(<PassageText text="hello world" highlight={null} />)
    expect(container.querySelector('mark')).toBeNull()
    expect(container.textContent).toBe('hello world')
  })

  it('renders plain passage when highlight does not match', () => {
    const { container } = render(
      <PassageText text="hello world" highlight="goodbye" />,
    )
    expect(container.querySelector('mark')).toBeNull()
    expect(container.textContent).toBe('hello world')
  })

  it('wraps the matched span in a <mark>', () => {
    const { container } = render(
      <PassageText
        text={MOCK_PASSAGE}
        highlight="intelligible differentia"
      />,
    )
    const mark = container.querySelector('mark')
    expect(mark).not.toBeNull()
    expect(mark!.textContent).toBe('intelligible differentia')
  })

  it('preserves the full passage text when a highlight matches', () => {
    const { container } = render(
      <PassageText
        text={MOCK_PASSAGE}
        highlight="intelligible differentia"
      />,
    )
    // The rendered text should equal the original passage (mark doesn't drop chars).
    expect(container.textContent).toBe(MOCK_PASSAGE)
  })

  it('applies className to the wrapper div', () => {
    const { container } = render(
      <PassageText text="hi" className="my-cls" />,
    )
    const div = container.firstChild as HTMLElement
    expect(div.className).toBe('my-cls')
  })

  it('applies className when highlight matches', () => {
    const { container } = render(
      <PassageText text={MOCK_PASSAGE} highlight="intelligible differentia" className="my-cls" />,
    )
    const div = container.firstChild as HTMLElement
    expect(div.className).toBe('my-cls')
  })
})
