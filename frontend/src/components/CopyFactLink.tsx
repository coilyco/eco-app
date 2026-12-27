import { useEffect, useId, useRef, useState } from "react"
import { useSearchParams } from "react-router-dom"
import { holdInView } from "../lib/holdInView"

interface Props {
  path: string
  params: Record<string, string>
  show?: string
  about: string
  /** Another `show=` value this page answers to and has no button for. */
  other?: string
}

export default function CopyFactLink({ path, params, show, about, other }: Props) {
  const [search] = useSearchParams()
  const [copied, setCopied] = useState(false)
  const [manual, setManual] = useState("")
  const root = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLInputElement>(null)
  const noteId = useId()
  const aimed = show !== undefined && search.get("show") === show

  // A link aimed at this fact brings it to mid-screen, so its heading shows above
  // it and the fact below.
  useEffect(() => {
    if (aimed && root.current) return holdInView(root.current, "center")
  }, [aimed])

  useEffect(() => {
    if (manual) box.current?.select()
  }, [manual])

  const copy = async () => {
    const query = new URLSearchParams(show ? { ...params, show } : params)
    const url = `${window.location.origin}${path}?${query}`
    try {
      await navigator.clipboard.writeText(url)
      setManual("")
      setCopied(true)
    } catch {
      setCopied(false)
      setManual(url)
    }
  }

  return (
    <div className="fact-link" ref={root}>
      <button
        type="button"
        className="k-btn"
        onClick={copy}
        aria-label={`Copy link to this: ${about}`}
        aria-describedby={noteId}
      >
        Copy link to this
      </button>
      {/* Read out as the button's description. Sighted players get it after the copy, in the status line. */}
      <span className="fact-link__note" id={noteId}>
        {show ? (
          <>
            Adds <code>show={show}</code>, so the link preview leads with {about}.
            {other ? ` ${other}` : ""}
          </>
        ) : (
          <>The link preview shows {about}.</>
        )}
      </span>
      <span className="fact-link__done" role="status">
        {copied ? `Copied. The link preview ${show ? "leads with" : "shows"} ${about}.` : ""}
      </span>
      {manual && (
        <label className="fact-link__manual">
          Your browser blocked copying. Copy this link:
          <input ref={box} className="k-input filter-input" readOnly value={manual} onFocus={(e) => e.target.select()} />
        </label>
      )}
    </div>
  )
}
