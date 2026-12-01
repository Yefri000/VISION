import { render } from '@testing-library/react'
import { VisionEye, type EyeState } from './VisionEye'

const states: EyeState[] = ['neutral', 'attentive', 'guarded', 'open', 'verifying', 'success', 'error', 'locked']

beforeAll(() => {
  window.matchMedia ??= ((q: string) => ({
    matches: false, media: q, onchange: null,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia
})

test.each(states)('renderiza el estado %s oculto para lectores de pantalla', (state) => {
  const { container } = render(<VisionEye state={state} />)
  const svg = container.querySelector('svg')!
  expect(svg).toHaveAttribute('aria-hidden', 'true')
})

test('en bloqueo, el anillo se vacía según el tiempo restante', () => {
  const { container } = render(<VisionEye state="locked" lockRemaining={0.25} />)
  const lit = [...container.querySelectorAll('line')].filter((l) => l.style.opacity === '0.9')
  expect(lit).toHaveLength(12)
})

test('el color sigue al estado', () => {
  const { container, rerender } = render(<VisionEye state="success" />)
  expect(container.querySelector('svg')!.style.color).toBe('var(--ok)')
  rerender(<VisionEye state="error" />)
  expect(container.querySelector('svg')!.style.color).toBe('var(--danger)')
})
