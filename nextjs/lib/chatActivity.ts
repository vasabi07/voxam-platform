/**
 * What the chat agent is doing right now, in words for the student.
 *
 * The server announces it in two ways, and both carry a tool name:
 *   - `tool_call`: the model chose a tool and it is about to run (recall_history, query_structure, ...)
 *   - `status`:    the graph announces a step that is plain code, such as the search that runs before the
 *                  first model call, or `compose` when a tool has finished and the answer is next.
 * No model writes these lines: the text is chosen here from the tool name, so it is instant and never wrong.
 */
export interface Activity {
  name: string
  args?: Record<string, unknown>
}

export function describeActivity(activity: Activity | null | undefined): string {
  if (!activity) return 'thinking'
  switch (activity.name) {
    case 'search_documents':
      return 'searching your documents'
    case 'search_documents_concept':
      return 'connecting ideas across your documents'
    case 'query_structure':
      return 'checking the structure of your document'
    case 'get_questions':
      return 'finding practice questions'
    case 'recall_history':
      // "auto" (the default) searches this chat and the most related earlier chats
      return activity.args?.scope === 'this_chat'
        ? 'looking back through this chat'
        : 'searching your chats'
    case 'web_search':
      return 'searching the web'
    case 'compose':
      return 'writing the answer'
    default:
      return 'thinking'
  }
}
