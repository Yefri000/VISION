import { solveChallenge } from './pow'

async function zeroBits(text: string) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)))
  let bits = 0
  for (const b of d) {
    if (b === 0) bits += 8
    else return bits + Math.clz32(b) - 24
  }
  return bits
}

test('resuelve un desafío con la dificultad pedida', async () => {
  const ch = { salt: 'abc123', difficulty: 10, expires: 0, token: 't' }
  const nonce = await solveChallenge(ch)
  expect(await zeroBits(`${ch.salt}:${nonce}`)).toBeGreaterThanOrEqual(10)
})
