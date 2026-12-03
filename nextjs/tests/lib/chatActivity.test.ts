import { describe, it, expect } from 'vitest'
import { describeActivity } from '@/lib/chatActivity'

describe('describeActivity', () => {
  it('says "thinking" when nothing has been announced', () => {
    expect(describeActivity(null)).toBe('thinking')
    expect(describeActivity(undefined)).toBe('thinking')
  })

  it('names the search a document question starts with', () => {
    expect(describeActivity({ name: 'search_documents' })).toBe('searching your documents')
    expect(describeActivity({ name: 'search_documents_concept' })).toBe('connecting ideas across your documents')
  })

  it('tells a search across chats from a lookup in this chat only', () => {
    expect(describeActivity({ name: 'recall_history', args: { scope: 'auto' } })).toBe('searching your chats')
    expect(describeActivity({ name: 'recall_history', args: { scope: 'all_chats' } })).toBe('searching your chats')
    expect(describeActivity({ name: 'recall_history' })).toBe('searching your chats')
    expect(describeActivity({ name: 'recall_history', args: { scope: 'this_chat' } })).toBe('looking back through this chat')
  })

  it('covers the other tools and the step after a tool finishes', () => {
    expect(describeActivity({ name: 'query_structure' })).toBe('checking the structure of your document')
    expect(describeActivity({ name: 'get_questions' })).toBe('finding practice questions')
    expect(describeActivity({ name: 'web_search' })).toBe('searching the web')
    expect(describeActivity({ name: 'compose' })).toBe('writing the answer')
  })

  it('falls back to "thinking" for a tool it does not know', () => {
    expect(describeActivity({ name: 'request_qp_form' })).toBe('thinking')
  })
})
