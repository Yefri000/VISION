/** Wordmark de VISION: tipografía de la interfaz con espaciado amplio, como texto real accesible. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span
      className={className}
      style={{ display: 'block', fontWeight: 600, letterSpacing: '0.42em', fontSize: '1.1875rem', lineHeight: 1, paddingLeft: '0.42em' }}
    >
      VISION
    </span>
  )
}
