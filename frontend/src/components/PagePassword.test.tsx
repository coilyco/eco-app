import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { MemoryRouter } from "react-router-dom"
import Card from "./Card"
import PagePassword from "./PagePassword"

function renderGate(path = "/replay", intro?: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <PagePassword intro={intro ? <Card data-testid="intro">{intro}</Card> : undefined}>
        <div data-testid="protected">secret surface</div>
      </PagePassword>
    </MemoryRouter>,
  )
}

// A fetch stub that answers GET /page-auth (the required-check) and
// POST /page-auth (the verify) from the given config.
function stubFetch({
  required,
  unlocked,
  accept,
  discord,
}: {
  required: boolean
  unlocked?: boolean
  accept?: string
  discord?: boolean
}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as { password: string }
        return new Response(JSON.stringify({ ok: body.password === accept }), { status: 200 })
      }
      return new Response(JSON.stringify({ required, unlocked, discord }), { status: 200 })
    }),
  )
}

beforeEach(() => {
  window.localStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

describe("PagePassword", () => {
  it("offers Discord sign-in beside the password when the server has it", async () => {
    stubFetch({ required: true, unlocked: false, discord: true })
    renderGate("/replay", "public numbers")
    const link = await screen.findByTestId("discord-login")
    expect(link).toHaveAttribute("href", "/auth/discord/login")
    expect(screen.getByTestId("gate-input")).toBeInTheDocument()
    expect(screen.getByTestId("intro")).toHaveTextContent("public numbers")
    expect(screen.queryByTestId("protected")).not.toBeInTheDocument()
  })

  it("offers only the password when the server has no Discord sign-in", async () => {
    stubFetch({ required: true, unlocked: false, discord: false })
    renderGate()
    await screen.findByTestId("page-gate")
    expect(screen.queryByTestId("discord-login")).not.toBeInTheDocument()
  })

  it("says why a Discord sign-in was refused", async () => {
    stubFetch({ required: true, unlocked: false, discord: true })
    renderGate("/replay?signin=not_staff")
    expect(await screen.findByTestId("signin-error")).toHaveTextContent("staff role")
  })

  it("renders children straight through when no password is required", async () => {
    stubFetch({ required: false })
    renderGate()
    await waitFor(() => expect(screen.getByTestId("protected")).toBeInTheDocument())
  })

  it("shows the prompt and unlocks on the right password", async () => {
    stubFetch({ required: true, accept: "open-sesame" })
    renderGate()

    await waitFor(() => expect(screen.getByTestId("page-gate")).toBeInTheDocument())
    expect(screen.queryByTestId("protected")).not.toBeInTheDocument()

    fireEvent.change(screen.getByTestId("gate-input"), { target: { value: "open-sesame" } })
    fireEvent.click(screen.getByTestId("gate-submit"))

    await waitFor(() => expect(screen.getByTestId("protected")).toBeInTheDocument())
    expect(window.localStorage.getItem("eco-app:page-unlocked")).toBe("1")
  })

  it("keeps the gate up and reports a mismatch on the wrong password", async () => {
    stubFetch({ required: true, accept: "open-sesame" })
    renderGate()

    await waitFor(() => expect(screen.getByTestId("page-gate")).toBeInTheDocument())
    fireEvent.change(screen.getByTestId("gate-input"), { target: { value: "nope" } })
    fireEvent.click(screen.getByTestId("gate-submit"))

    await waitFor(() => expect(screen.getByTestId("gate-error")).toBeInTheDocument())
    expect(screen.queryByTestId("protected")).not.toBeInTheDocument()
  })

  it("prompts a flagged browser the server says is locked", async () => {
    window.localStorage.setItem("eco-app:page-unlocked", "1")
    stubFetch({ required: true, unlocked: false, accept: "open-sesame" })
    renderGate()
    await waitFor(() => expect(screen.getByTestId("page-gate")).toBeInTheDocument())
    expect(screen.queryByTestId("protected")).not.toBeInTheDocument()
  })

  it("skips the prompt when the server says unlocked, with no local flag", async () => {
    stubFetch({ required: true, unlocked: true })
    renderGate()
    await waitFor(() => expect(screen.getByTestId("protected")).toBeInTheDocument())
    expect(screen.queryByTestId("page-gate")).not.toBeInTheDocument()
  })

  it("never prompts when no password is required, whatever `unlocked` says", async () => {
    stubFetch({ required: false, unlocked: false })
    renderGate()
    await waitFor(() => expect(screen.getByTestId("protected")).toBeInTheDocument())
  })

  it("skips the prompt when the browser already unlocked", async () => {
    window.localStorage.setItem("eco-app:page-unlocked", "1")
    stubFetch({ required: true, accept: "open-sesame" })
    renderGate()
    await waitFor(() => expect(screen.getByTestId("protected")).toBeInTheDocument())
    expect(screen.queryByTestId("page-gate")).not.toBeInTheDocument()
  })

  it("keeps one level 1 heading when the page brings its own intro", async () => {
    stubFetch({ required: true })
    const { container, unmount } = renderGate("/replay", "front door")
    await screen.findByTestId("page-gate")
    expect(screen.getByRole("heading", { level: 2, name: "Password required" })).toBeInTheDocument()
    expect(container.querySelectorAll("h1")).toHaveLength(0)
    unmount()

    renderGate("/replay")
    expect(await screen.findByRole("heading", { level: 1, name: "Password required" })).toBeInTheDocument()
  })
})
