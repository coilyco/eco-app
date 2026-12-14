// A request that never reached the server is not an empty answer (COI-4533).

export class Unreachable extends Error {
  constructor() {
    super("This device could not reach the server.")
    this.name = "Unreachable"
  }
}

export async function request(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init)
  } catch (error) {
    if (init?.signal?.aborted) throw error
    throw new Unreachable()
  }
}

/** A panel's `.catch`: a failed answer leaves the panel empty, no answer at all is passed on. */
export function orNull(error: unknown): null {
  if (error instanceof Unreachable) throw error
  return null
}

/** Several panels read at once. It never arrived only if none of them did. */
export async function panels<T extends unknown[]>(
  reads: readonly [...{ [K in keyof T]: Promise<T[K]> }],
): Promise<{ [K in keyof T]: T[K] | null }> {
  const settled = await Promise.allSettled(reads)
  const lost = settled.every((r) => r.status === "rejected" && r.reason instanceof Unreachable)
  if (lost) throw new Unreachable()
  return settled.map((r) => (r.status === "fulfilled" ? r.value : null)) as { [K in keyof T]: T[K] | null }
}
