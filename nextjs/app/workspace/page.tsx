import { redirect } from "next/navigation"

// The workspace home is the library (/study). This used to be a "Dashboard" page ("Overview of your VoiceExam
// activity", the old product name) that was not in the nav and only repeated the voice-minutes widget the nav
// already shows. Post-login, the nav logo and the welcome email all go to the library.
export default function WorkspaceHome() {
  redirect("/workspace/documents")
}
