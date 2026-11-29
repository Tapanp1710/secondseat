/** The Kaira mark: a static lit sphere (CSS only; the live orb belongs to the voice workspace, not the chrome). */
export function KairaMark({ size = 22 }: { size?: number }) {
  return (
    <span aria-hidden className="inline-block shrink-0 rounded-full"
      style={{ width: size, height: size, background: 'radial-gradient(circle at 34% 30%, #e6eeff 0%, #9fbaff 22%, #5b7fe0 58%, #1c2a52 100%)', boxShadow: '0 0 0 1px rgba(255,255,255,0.08), 0 0 14px rgba(130,167,255,0.35)' }} />
  );
}
