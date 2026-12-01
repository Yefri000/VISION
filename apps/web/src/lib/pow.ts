/** Resuelve el desafío de prueba de trabajo del servidor (ver backend/src/vision/auth/challenge.py). */

export type Challenge = { salt: string; difficulty: number; expires: number; token: string }

function leadingZeroBits(bytes: Uint8Array): number {
  let bits = 0
  for (const b of bytes) {
    if (b === 0) {
      bits += 8
      continue
    }
    return bits + Math.clz32(b) - 24
  }
  return bits
}

export async function solveChallenge(ch: Challenge, signal?: AbortSignal): Promise<string> {
  const enc = new TextEncoder()
  for (let nonce = 0; ; nonce++) {
    if (signal?.aborted) throw new DOMException('cancelado', 'AbortError')
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', enc.encode(`${ch.salt}:${nonce}`)))
    if (leadingZeroBits(digest) >= ch.difficulty) return String(nonce)
  }
}
